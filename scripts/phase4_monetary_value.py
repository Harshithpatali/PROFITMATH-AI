#!/usr/bin/env python3
"""Phase 4 monetary customer value: expected retailer receipts, not profit."""
import argparse, hashlib, json
from pathlib import Path
import duckdb, numpy as np, pandas as pd
from scipy.stats import spearmanr
from scipy.special import hyp2f1
from lifetimes import BetaGeoFitter, GammaGammaFitter

def q(p): return "'" + str(p.resolve()).replace("'", "''") + "'"
def metric(p,y):
 p=np.asarray(p,float); y=np.asarray(y,float); e=p-y
 if p.shape!=y.shape or not np.isfinite(p).all() or not np.isfinite(y).all(): raise ValueError("Invalid metric inputs")
 return {"mae":float(np.abs(e).mean()),"rmse":float(np.sqrt(np.mean(e**2))),"mean_error_pred_minus_actual":float(e.mean()),"actual_total":float(y.sum()),"predicted_total":float(p.sum())}
def bg_predict(m,f,rec,t,h):
 f=np.asarray(f,float); rec=np.asarray(rec,float); t=np.asarray(t,float)
 p=m.conditional_expected_number_of_purchases_up_to_time(h,f,rec,t).astype(float)
 zmask=f==0
 if zmask.any():
  r,alpha,a,b=(float(m.params_[k]) for k in ["r","alpha","a","b"])
  x=f[zmask]; age=t[zmask]; z=h/(alpha+age+h)
  hyp=hyp2f1(r+x,b+x,a+b+x-1,z)
  p[zmask]=(a+b+x-1)/(a-1)*(1-hyp*((alpha+age)/(alpha+age+h))**(r+x))
 if not np.isfinite(p).all() or (p < -1e-9).any(): raise ValueError("Invalid BG/NBD predictions")
 return np.maximum(p,0)
def main():
 ap=argparse.ArgumentParser()
 ap.add_argument("--input",default="data/phase2e/transaction_analytics_contract.parquet")
 ap.add_argument("--output-dir",default="reports/phase4")
 ap.add_argument("--seed",type=int,default=20261209)
 a=ap.parse_args(); src=Path(a.input); out=Path(a.output_dir); out.mkdir(parents=True,exist_ok=True)
 if not src.is_file() or src.stat().st_size==0: raise SystemExit("Missing Phase 2E Parquet")
 con=duckdb.connect(); con.execute("SET threads=2"); con.execute("SET memory_limit='4GB'")
 con.execute(f"CREATE VIEW tx AS SELECT * FROM read_parquet({q(src)})")
 cols={r[0] for r in con.execute("DESCRIBE tx").fetchall()}
 req={"household_key","BASKET_ID","DAY","SALES_VALUE","customer_receipt_value_eligible"}
 if req-cols: raise SystemExit("Missing columns: "+", ".join(sorted(req-cols)))
 days=[int(x[0]) for x in con.execute("SELECT DISTINCT try_cast(DAY AS BIGINT) FROM tx WHERE try_cast(DAY AS BIGINT) IS NOT NULL ORDER BY 1").fetchall()]
 if len(days)<30: raise SystemExit("Insufficient DAY indices")
 di=max(1,int(np.floor(len(days)*.70))-1); vi=max(di+1,int(np.floor(len(days)*.85))-1)
 de=days[di]; ve=days[vi]; horizon=ve-de
 if horizon<=0: raise SystemExit("Invalid validation horizon")
 # One monetary event = one household-day; sum eligible SALES_VALUE lines.
 con.execute(f"""CREATE TABLE dev_events AS SELECT household_key,try_cast(DAY AS BIGINT) day_idx,
 sum(try_cast(SALES_VALUE AS DOUBLE)) receipts FROM tx
 WHERE customer_receipt_value_eligible=true AND nullif(trim(household_key),'') IS NOT NULL
 AND try_cast(DAY AS BIGINT)<={de}
 GROUP BY household_key,try_cast(DAY AS BIGINT) HAVING sum(try_cast(SALES_VALUE AS DOUBLE))>0""")
 d=con.execute("""SELECT household_key,min(day_idx) first_day,max(day_idx) last_day,count(*) purchase_days,
 sum(receipts) observed_receipts,avg(receipts) mean_day_receipts,median(receipts) median_day_receipts
 FROM dev_events GROUP BY household_key""").fetchdf()
 if len(d)<100: raise SystemExit("Too few development households")
 d["frequency"]=d.purchase_days-1; d["recency"]=d.last_day-d.first_day; d["T"]=de-d.first_day
 d=d[(d["T"]>0)&(d["frequency"]>=0)&(d["recency"]>=0)&(d["recency"]<=d["T"])].copy()
 if len(d)<100 or (d.mean_day_receipts<=0).any() or not np.isfinite(d.mean_day_receipts).all(): raise SystemExit("Invalid monetary cohort")
 v=con.execute(f"""SELECT household_key,count(*) actual_purchase_days,sum(receipts) actual_receipts FROM (
 SELECT household_key,try_cast(DAY AS BIGINT) day_idx,sum(try_cast(SALES_VALUE AS DOUBLE)) receipts
 FROM tx WHERE customer_receipt_value_eligible=true AND nullif(trim(household_key),'') IS NOT NULL
 AND try_cast(DAY AS BIGINT)>{de} AND try_cast(DAY AS BIGINT)<={ve}
 GROUP BY household_key,try_cast(DAY AS BIGINT) HAVING sum(try_cast(SALES_VALUE AS DOUBLE))>0)
 GROUP BY household_key""").fetchdf()
 s=d.merge(v,on="household_key",how="left")
 s["actual_purchase_days"]=s.actual_purchase_days.fillna(0).astype(int); s["actual_receipts"]=s.actual_receipts.fillna(0.0)
 bg=None; fit_errors=[]
 for penalty in [0.01,0.1,1.0]:
  m=BetaGeoFitter(penalizer_coef=penalty)
  try:
   m.fit(s.frequency.to_numpy(dtype=np.int64),s.recency.to_numpy(float),s["T"].to_numpy(float),verbose=False)
   if np.isfinite(m.params_.to_numpy(float)).all() and (m.params_>0).all(): bg=m; break
   fit_errors.append(str(penalty)+": invalid parameters")
  except Exception as e: fit_errors.append(str(penalty)+": "+type(e).__name__+": "+str(e))
 if bg is None: raise SystemExit("BG/NBD fit failed: "+" | ".join(fit_errors))
 events=bg_predict(bg,s.frequency,s.recency,s["T"],float(horizon))
 # Gamma-Gamma diagnostics use repeat buyers only; one-time buyers are not fitted.
 rep=s[s.frequency>0].copy(); rho=pval=float("nan"); ci=[float("nan"),float("nan")]
 gate=False; reason="insufficient_repeat_customers"; gg=None; gg_error=None
 if len(rep)>=30:
  z=spearmanr(rep.frequency,rep.mean_day_receipts); rho=float(z.statistic); pval=float(z.pvalue)
  rng=np.random.default_rng(a.seed); boot=[]
  fx=rep.frequency.to_numpy(float); mx=rep.mean_day_receipts.to_numpy(float)
  for _ in range(1000):
   ix=rng.integers(0,len(rep),len(rep)); r=spearmanr(fx[ix],mx[ix]).statistic
   if np.isfinite(r): boot.append(float(r))
  if len(boot)>=900: ci=[float(np.quantile(boot,.025)),float(np.quantile(boot,.975))]
  gate=bool(np.isfinite(rho) and abs(rho)<.10 and ci[0]<=0<=ci[1])
  reason="independence_screen_passed" if gate else "frequency_monetary_independence_screen_not_passed"
 if gate:
  try:
   m=GammaGammaFitter(penalizer_coef=.01)
   m.fit(rep.frequency.to_numpy(float),rep.mean_day_receipts.to_numpy(float),verbose=False)
   if np.isfinite(m.params_.to_numpy(float)).all() and (m.params_>0).all(): gg=m
   else: gg_error="invalid_parameters"
  except Exception as e: gg_error=type(e).__name__+": "+str(e)
  if gg is None: reason="gamma_gamma_fit_failed"
 global_mean=float(s.mean_day_receipts.mean())
 repeat_mean=float(rep.mean_day_receipts.mean()) if len(rep) else global_mean
 s["bg_nbd_expected_purchase_days"]=events
 s["baseline_historical_rate_x_customer_mean"]=s.frequency/s["T"]*horizon*s.mean_day_receipts
 s["baseline_historical_rate_x_global_mean"]=s.frequency/s["T"]*horizon*global_mean
 s["baseline_bg_nbd_x_global_mean"]=events*global_mean
 preds={"historical_rate_x_customer_mean":s.baseline_historical_rate_x_customer_mean.to_numpy(),
 "historical_rate_x_global_mean":s.baseline_historical_rate_x_global_mean.to_numpy(),
 "bg_nbd_x_global_mean":s.baseline_bg_nbd_x_global_mean.to_numpy()}
 if gg is not None:
  avg=np.asarray(gg.conditional_expected_average_profit(s.frequency.to_numpy(float),s.mean_day_receipts.to_numpy(float)),float)
  avg[s.frequency.to_numpy()==0]=repeat_mean
  if not np.isfinite(avg).all() or (avg<=0).any(): raise SystemExit("Invalid Gamma-Gamma average receipt estimates")
  s["gamma_gamma_expected_average_day_receipts"]=avg
  s["forecast_receipts_gamma_gamma"]=events*avg
  preds["bg_nbd_x_gamma_gamma"]=s.forecast_receipts_gamma_gamma.to_numpy()
 else:
  s["gamma_gamma_expected_average_day_receipts"]=np.nan; s["forecast_receipts_gamma_gamma"]=np.nan
 actual=s.actual_receipts.to_numpy(float); results={k:metric(p,actual) for k,p in preds.items()}
 # Paired customer bootstrap MAE differences against simplest customer baseline.
 rng=np.random.default_rng(a.seed); base=preds["historical_rate_x_customer_mean"]; boot_ci={}
 for name,p in preds.items():
  dif=[]
  for _ in range(1000):
   ix=rng.integers(0,len(s),len(s)); dif.append(float(np.mean(np.abs(p[ix]-actual[ix])-np.abs(base[ix]-actual[ix]))))
  boot_ci[name]=[float(np.quantile(dif,.025)),float(np.quantile(dif,.975))]
 s.to_csv(out/"monetary_validation_predictions.csv",index=False)
 d.to_csv(out/"development_monetary_customer_summary.csv",index=False)
 h=hashlib.sha256()
 with src.open("rb") as f:
  for b in iter(lambda:f.read(8*1024*1024),b""): h.update(b)
 summary={"phase":"4","source_sha256":h.hexdigest(),
 "time_index":{"type":"sequential DAY index, not calendar dates","distinct_days":len(days),"development_end_day_inclusive":de,
 "validation_end_day_inclusive":ve,"final_holdout_start_day_exclusive":ve,"development_share":(di+1)/len(days),
 "validation_share":(vi-di)/len(days),"final_holdout_share":(len(days)-vi-1)/len(days),"final_holdout_customer_rows_materialized":False},
 "monetary_observation_unit":"One household purchase-day; sum positive eligible SALES_VALUE lines across all baskets/products on that day, matching Phase 3.",
 "zero_frequency_policy":"frequency=0 means exactly one observed development purchase-day. Retain in BG/NBD; exclude from Gamma-Gamma fitting; use pooled repeat-customer mean monetary value as fallback if Gamma-Gamma is approved. Households with no development purchase-day are outside the scoreable cohort.",
 "development":{"households":len(s),"purchase_day_events":int(s.purchase_days.sum()),"repeat_customers":int((s.frequency>0).sum()),
 "one_purchase_day_customers":int((s.frequency==0).sum()),"mean_purchase_day_receipts":global_mean,
 "total_retailer_receipts":float(s.observed_receipts.sum())},
 "bg_nbd":{"penalizer":float(bg.penalizer_coef),"parameters":{k:float(v) for k,v in bg.params_.items()},"validation_horizon_days":int(horizon)},
 "gamma_gamma":{"repeat_customer_fit_rows":len(rep),"spearman_rho":rho,"spearman_p_value":pval,"bootstrap_95ci":ci,
 "independence_screen_rule":"abs(Spearman rho) < 0.10 and 95% customer-bootstrap interval includes zero",
 "independence_screen_passed":gate,"reason":reason,"fitted":gg is not None,"fit_error":gg_error,
 "parameters":({k:float(v) for k,v in gg.params_.items()} if gg is not None else None),
 "caveat":"A frequency/monetary independence screen is necessary but not sufficient; distributional fit and temporal stability remain to be assessed."},
 "validation_metrics_retailer_receipts":results,"bootstrap_mae_difference_vs_customer_baseline":boot_ci,
 "interpretation":"Forecasts are expected retailer SALES_VALUE receipts, not customer-paid spend, CLV profit, gross margin or contribution profit.",
 "cost_boundary":"No COGS, fulfilment, payment, service, returns or campaign-cost ledger is present. No profit scenario is produced in Phase 4.",
 "limitations":["One chronological validation window only; rolling-origin and temporal stability checks remain necessary.",
 "Gamma-Gamma screen does not prove model assumptions.","Final chronological holdout customer rows were not queried, scored or used for model selection.",
 "Households with no positive purchase-day in development cannot be scored by this history-based model."],
 "outputs":["phase4_monetary_value_summary.json","development_monetary_customer_summary.csv","monetary_validation_predictions.csv"]}
 (out/"phase4_monetary_value_summary.json").write_text(json.dumps(summary,indent=2,allow_nan=False),encoding="utf-8")
 print(json.dumps({"gamma_gamma":summary["gamma_gamma"],"validation_metrics_retailer_receipts":results,"time_index":summary["time_index"]},indent=2,allow_nan=False))
 con.close()
if __name__=="__main__": main()
