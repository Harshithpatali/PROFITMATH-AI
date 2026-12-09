#!/usr/bin/env python3
"""Phase 3 household purchase behaviour and leakage-safe BG/NBD baseline."""
from __future__ import annotations
import argparse, hashlib, json
from pathlib import Path
import duckdb
import numpy as np
import pandas as pd
from scipy.special import hyp2f1
from lifetimes import BetaGeoFitter

def q(p):
    return "'" + str(p.resolve()).replace("'", "''") + "'"
def sha256(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda:f.read(8*1024*1024),b""): h.update(b)
    return h.hexdigest()

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--input",default="data/phase2e/transaction_analytics_contract.parquet")
    ap.add_argument("--output-dir",default="reports/phase3")
    ap.add_argument("--seed",type=int,default=20261209)
    a=ap.parse_args()
    src=Path(a.input); out=Path(a.output_dir); out.mkdir(parents=True,exist_ok=True)
    if not src.is_file() or src.stat().st_size==0: raise SystemExit("Missing Phase 2E transaction Parquet")
    con=duckdb.connect()
    con.execute("SET threads=2"); con.execute("SET memory_limit='4GB'")
    con.execute("SET preserve_insertion_order=false")
    con.execute(f"CREATE VIEW tx AS SELECT * FROM read_parquet({q(src)})")
    cols={r[0] for r in con.execute("DESCRIBE tx").fetchall()}
    required={"household_key","BASKET_ID","DAY","SALES_VALUE","customer_receipt_value_eligible"}
    if required-cols: raise SystemExit("Phase 2E schema missing: "+", ".join(sorted(required-cols)))

    # Only ordered DAY index values establish split boundaries. Customer-level
    # rows from the sealed final period are never materialized or queried.
    days=[int(x[0]) for x in con.execute("""
      SELECT DISTINCT try_cast(DAY AS BIGINT) d FROM tx
      WHERE try_cast(DAY AS BIGINT) IS NOT NULL ORDER BY d
    """).fetchall()]
    if len(days)<30: raise SystemExit("Insufficient distinct DAY values")
    dev_i=max(1,int(np.floor(len(days)*.70))-1)
    val_i=max(dev_i+1,int(np.floor(len(days)*.85))-1)
    dev_end=days[dev_i]; val_end=days[val_i]; first_day=days[0]
    dev_days=dev_end-first_day+1; val_days=val_end-dev_end
    if dev_days<=0 or val_days<=0: raise SystemExit("Invalid chronological cutoffs")

    # One household purchase-day event; not item lines or separate baskets.
    con.execute(f"""
      CREATE TABLE purchase_days AS
      SELECT household_key, try_cast(DAY AS BIGINT) day_index,
             count(DISTINCT BASKET_ID) baskets_on_day,
             sum(try_cast(SALES_VALUE AS DOUBLE)) retailer_receipts,
             count(*) receipt_lines
      FROM tx
      WHERE customer_receipt_value_eligible=true
        AND nullif(trim(household_key),'') IS NOT NULL
        AND try_cast(DAY AS BIGINT)<={dev_end}
      GROUP BY household_key,try_cast(DAY AS BIGINT)
    """)
    events=con.execute("SELECT count(*) FROM purchase_days").fetchone()[0]
    dev=con.execute("""
      SELECT household_key,min(day_index) first_day,max(day_index) last_day,
        count(*) frequency_events,sum(baskets_on_day) basket_count,
        sum(retailer_receipts) retailer_receipts,sum(receipt_lines) receipt_lines
      FROM purchase_days GROUP BY household_key
    """).fetchdf()
    if dev.empty: raise SystemExit("No eligible development purchase events")
    dev["recency"]=dev.last_day-dev.first_day
    dev["T"]=dev_end-dev.first_day
    dev["frequency"]=dev.frequency_events-1
    dev["cohort_28d"]=((dev.first_day-first_day)//28).astype(int)
    dev["customer_age_days"]=dev_end-dev.first_day
    dev.to_csv(out/"development_customer_summary.csv",index=False)

    desc={"households":int(len(dev)),"purchase_day_events":int(events),
      "repeat_purchase_households":int((dev.frequency>0).sum()),
      "repeat_purchase_rate":float((dev.frequency>0).mean()),
      "median_purchase_days":float(dev.frequency_events.median()),
      "mean_purchase_days":float(dev.frequency_events.mean()),
      "median_repeat_frequency":float(dev.frequency.median()),
      "median_recency_days":float(dev.recency.median()),
      "development_retailer_receipts":float(dev.retailer_receipts.sum()),
      "receipt_measure":"SALES_VALUE retailer receipts; not customer-paid spend, CLV or profit"}
    cohort=dev.groupby("cohort_28d",as_index=False).agg(
      households=("household_key","nunique"),
      repeat_households=("frequency",lambda x:int((x>0).sum())),
      repeat_purchase_rate=("frequency",lambda x:float((x>0).mean())),
      mean_purchase_days=("frequency_events","mean"),
      mean_recency_days=("recency","mean"),
      observed_retailer_receipts=("retailer_receipts","sum"),
      cohort_first_day_min=("first_day","min"),cohort_first_day_max=("first_day","max"))
    cohort.to_csv(out/"cohort_28day_development.csv",index=False)

    # Validation outcomes are queried only for the next time interval.
    val=con.execute(f"""
      SELECT household_key,count(DISTINCT try_cast(DAY AS BIGINT)) actual_purchase_days
      FROM tx WHERE customer_receipt_value_eligible=true
        AND nullif(trim(household_key),'') IS NOT NULL
        AND try_cast(DAY AS BIGINT)>{dev_end}
        AND try_cast(DAY AS BIGINT)<={val_end}
      GROUP BY household_key
    """).fetchdf()
    md=dev[["frequency","recency","T"]].copy()
    # lifetimes 0.11.3 expects finite numeric vectors. Explicitly coerce and
    # use integer frequency; do not let pandas extension/object dtypes reach autograd.
    for col in ["frequency","recency","T"]:
      md[col]=pd.to_numeric(md[col],errors="coerce")
    md=md.replace([np.inf,-np.inf],np.nan).dropna()
    md=md[(md["T"]>0)&(md["frequency"]>=0)&(md["recency"]>=0)&(md["recency"]<=md["T"])]
    md=md[(md["frequency"]==np.floor(md["frequency"])) &
          (md["recency"]==np.floor(md["recency"])) &
          (md["T"]==np.floor(md["T"]))]
    md["frequency"]=md["frequency"].astype("int64")
    md["recency"]=md["recency"].astype("int64")
    md["T"]=md["T"].astype("int64")
    if len(md)<100: raise SystemExit(f"Too few valid development customers for BG/NBD: {len(md)}")
    if not np.isfinite(md[["frequency","recency","T"]].to_numpy(dtype=float)).all():
      raise SystemExit("Non-finite BG/NBD input remains after validation")
    fit=None; fit_errors=[]
    for penalty in [0.01,0.1,1.0]:
      candidate=BetaGeoFitter(penalizer_coef=penalty)
      try:
        candidate.fit(md["frequency"].to_numpy(dtype=np.int64),
                      md["recency"].to_numpy(dtype=np.float64),
                      md["T"].to_numpy(dtype=np.float64),verbose=False)
        if np.isfinite(candidate.params_.to_numpy(dtype=float)).all() and (candidate.params_>0).all():
          fit=candidate
          break
        fit_errors.append(f"penalizer={penalty}: non-finite/non-positive parameters")
      except Exception as exc:
        fit_errors.append(f"penalizer={penalty}: {type(exc).__name__}: {exc}")
    if fit is None:
      raise SystemExit("BG/NBD failed for all penalizers. "
        f"rows={len(md)}, repeat_customers={(md.frequency>0).sum()}, "
        f"frequency_range=({md.frequency.min()},{md.frequency.max()}), "
        f"recency_range=({md.recency.min()},{md.recency.max()}), "
        f"T_range=({md['T'].min()},{md['T'].max()}); "+" | ".join(fit_errors))
    params={k:float(v) for k,v in fit.params_.items()}
    if not all(np.isfinite(list(params.values()))) or any(v<=0 for v in params.values()):
      raise SystemExit("BG/NBD returned invalid parameters")
    scored=dev.loc[md.index,["household_key","frequency","recency","T"]].copy()
    # lifetimes 0.11.3 takes log(hyp2f1(...)) internally. For x=0 and
    # a+b+x-1<0, the hypergeometric value can be negative; taking its log
    # creates NaN even though the BG/NBD expectation itself is finite.
    # Evaluate equation (10) directly for this boundary, preserving sign.
    freq=scored["frequency"].to_numpy(dtype=np.float64)
    recency=scored["recency"].to_numpy(dtype=np.float64)
    age=scored["T"].to_numpy(dtype=np.float64)
    horizon=float(val_days)
    pred=fit.conditional_expected_number_of_purchases_up_to_time(
      horizon,freq,recency,age).astype(float)
    zero_frequency=(freq==0)
    if zero_frequency.any():
      r,alpha,beta_shape,dropout_shape=(float(fit.params_[k]) for k in ["r","alpha","a","b"])
      x=freq[zero_frequency]
      customer_age=age[zero_frequency]
      z=horizon/(alpha+customer_age+horizon)
      c=beta_shape+dropout_shape+x-1.0
      h=hyp2f1(r+x,dropout_shape+x,c,z)
      first=(beta_shape+dropout_shape+x-1.0)/(beta_shape-1.0)
      second=1.0-h*((alpha+customer_age)/(alpha+customer_age+horizon))**(r+x)
      # For x=0 the BG/NBD denominator is exactly one; recency cancels.
      boundary_prediction=first*second
      if not np.isfinite(boundary_prediction).all():
        raise SystemExit("Direct BG/NBD boundary calculation returned non-finite values")
      if (boundary_prediction < -1e-10).any():
        raise SystemExit("Direct BG/NBD boundary calculation returned negative expectations")
      pred[zero_frequency]=boundary_prediction
    if not np.isfinite(pred).all():
      bad=np.flatnonzero(~np.isfinite(pred))[:10].tolist()
      raise SystemExit(f"BG/NBD returned non-finite validation predictions at row indices {bad}")
    scored["bg_nbd_expected_validation_purchase_days"]=pred
    scored["bg_nbd_zero_frequency_boundary"]=zero_frequency.astype(int)
    scored["historical_rate_baseline"]=np.where(scored["T"]>0,scored.frequency/scored["T"]*val_days,0.0)
    scored["zero_baseline"]=0.0
    scored=scored.merge(val,on="household_key",how="left")
    scored["actual_purchase_days"]=scored.actual_purchase_days.fillna(0).astype(int)
    scored.to_csv(out/"bg_nbd_validation_predictions.csv",index=False)

    def metrics(p,y):
      p=np.asarray(p,dtype=float); y=np.asarray(y,dtype=float)
      if p.shape!=y.shape or not np.isfinite(p).all() or not np.isfinite(y).all():
        raise SystemExit("Metric inputs have shape mismatch or non-finite values")
      e=p-y
      return {"mae":float(np.mean(np.abs(e))),"rmse":float(np.sqrt(np.mean(e**2))),
        "mean_error_pred_minus_actual":float(np.mean(e)),
        "actual_total":int(np.sum(y)),"predicted_total":float(np.sum(p))}
    actual=scored.actual_purchase_days.to_numpy()
    mm={"bg_nbd":metrics(scored.bg_nbd_expected_validation_purchase_days,actual),
        "historical_rate":metrics(scored.historical_rate_baseline,actual),
        "zero":metrics(scored.zero_baseline,actual)}
    rng=np.random.default_rng(a.seed); n=len(scored); diffs=[]
    pred=scored.bg_nbd_expected_validation_purchase_days.to_numpy()
    base=scored.historical_rate_baseline.to_numpy()
    for _ in range(1000):
      ix=rng.integers(0,n,n)
      diffs.append(float(np.mean(np.abs(pred[ix]-actual[ix]))-np.mean(np.abs(base[ix]-actual[ix]))))
    ci=[float(np.quantile(diffs,.025)),float(np.quantile(diffs,.975))]
    summary={"phase":"3","method":"BG/NBD fitted on development, evaluated on next chronological window",
      "source_sha256":sha256(src),
      "time_index":{"type":"sequential DAY index, not calendar dates","distinct_days":len(days),
        "observed_min_day":first_day,"development_end_day_inclusive":dev_end,
        "validation_end_day_inclusive":val_end,"final_holdout_start_day_exclusive":val_end,
        "development_distinct_day_share":(dev_i+1)/len(days),
        "validation_distinct_day_share":(val_i-dev_i)/len(days),
        "final_holdout_distinct_day_share":(len(days)-val_i-1)/len(days),
        "final_holdout_customer_rows_materialized":False},
      "purchase_event_definition":"one household purchase day with positive retailer SALES_VALUE; multiple baskets/items that day count once",
      "development_descriptives":desc,
      "cohort_definition":"28-day bins from earliest development DAY index; not calendar months",
      "bg_nbd":{"fit_customers":int(len(md)),"penalizer_coef":float(fit.penalizer_coef),"parameters":params,
        "zero_frequency_boundary_rows":int(zero_frequency.sum()),"zero_frequency_boundary_method":"direct BG/NBD equation (10) evaluation without log-transforming the signed hypergeometric term",\n        "validation_days":int(val_days),"validation_metrics":mm,
        "mae_difference_bg_nbd_minus_historical_rate_bootstrap_95ci":ci,
        "beats_historical_rate_on_validation_mae":bool(mm["bg_nbd"]["mae"]<mm["historical_rate"]["mae"]),\n        "all_validation_predictions_finite":bool(np.isfinite(pred).all()),
        "model_selection_rule":"Retain BG/NBD as candidate only if validation MAE beats historical-rate baseline; otherwise prefer the simpler baseline."},
      "limitations":["Final chronological holdout customer rows were not queried or used.",
        "BG/NBD models repeat-purchase activity, not monetary CLV or contribution profit.",
        "SALES_VALUE is retailer receipts, not verified customer-paid spend.",
        "No full COGS or operating-cost assumptions are available.",
        "Only one temporal validation window is used; rolling-origin validation and parameter sensitivity remain required."],
      "outputs":["phase3_customer_behaviour_summary.json","development_customer_summary.csv",
        "cohort_28day_development.csv","bg_nbd_validation_predictions.csv"]}
    (out/"phase3_customer_behaviour_summary.json").write_text(json.dumps(summary,indent=2),encoding="utf-8")
    print(json.dumps({"time_index":summary["time_index"],"descriptives":desc,"bg_nbd":summary["bg_nbd"]},indent=2))
    con.close()

if __name__=="__main__": main()
