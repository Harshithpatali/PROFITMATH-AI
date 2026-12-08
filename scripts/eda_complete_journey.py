#!/usr/bin/env python3
"""Chunked, read-only structural, relational and exploratory audit of Complete Journey."""
from __future__ import annotations
import argparse, hashlib, json
from collections import Counter
from pathlib import Path
import pandas as pd

TABLES=["transaction_data.csv","product.csv","hh_demographic.csv","campaign_desc.csv","campaign_table.csv","coupon.csv","coupon_redempt.csv","causal_data.csv"]

def sha256(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for b in iter(lambda:f.read(4*1024*1024),b""): h.update(b)
    return h.hexdigest()

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--data-dir",default="data/raw")
    ap.add_argument("--output-dir",default="reports/eda")
    ap.add_argument("--chunksize",type=int,default=500000)
    ap.add_argument("--max-rows-per-file",type=int,default=0,help="Smoke-test cap; 0 means all rows")
    a=ap.parse_args()
    root,out=Path(a.data_dir),Path(a.output_dir); out.mkdir(parents=True,exist_ok=True)
    missing=[n for n in TABLES if not (root/n).exists()]
    if missing: raise SystemExit("Missing files: "+", ".join(missing))
    small={n:pd.read_csv(root/n,low_memory=False) for n in TABLES if n not in ("transaction_data.csv","causal_data.csv")}
    prod,dem,camp,assign,coupon,red=(small[n] for n in ["product.csv","hh_demographic.csv","campaign_desc.csv","campaign_table.csv","coupon.csv","coupon_redempt.csv"])
    prod_ids=set(prod.PRODUCT_ID.dropna().astype(str))
    campaign_ids=set(camp.CAMPAIGN.dropna().astype(str))
    coupon_ids=set(coupon.COUPON_UPC.dropna().astype(str))
    campaign_hh=set(assign.household_key.dropna().astype(str))
    report={"dataset":"dunnhumby The Complete Journey","scope":"Read-only structural, relational and descriptive EDA; no predictive or causal models","files":{},"relationships":{},"transaction_quality":{},"causal_panel_quality":{},"warnings":[],"method":{"chunk_size":a.chunksize,"max_rows_per_file":a.max_rows_per_file or None,"no_rows_dropped":True,"quantiles":"deterministic 1-in-20 systematic transaction sample"}}
    for n,df in small.items():
        report["files"][n]={"rows":len(df),"columns":list(df.columns),"bytes":(root/n).stat().st_size,"sha256":sha256(root/n),"duplicate_full_rows":int(df.duplicated().sum()),"missing_by_column":{str(k):int(v) for k,v in df.isna().sum().items() if int(v)>0}}
    report["relationships"]={
      "product_key":{"rows":len(prod),"distinct":int(prod.PRODUCT_ID.nunique()),"duplicate_rows":int(prod.PRODUCT_ID.duplicated().sum()),"nulls":int(prod.PRODUCT_ID.isna().sum())},
      "demographic_household_key":{"rows":len(dem),"distinct":int(dem.household_key.nunique()),"duplicate_rows":int(dem.household_key.duplicated().sum()),"nulls":int(dem.household_key.isna().sum())},
      "campaign_key":{"rows":len(camp),"distinct":int(camp.CAMPAIGN.nunique()),"duplicate_rows":int(camp.CAMPAIGN.duplicated().sum())},
      "coupon_exact_duplicate_rows":int(coupon.duplicated().sum()),
      "coupon_mapping_duplicate_rows":int(coupon.duplicated(["COUPON_UPC","PRODUCT_ID","CAMPAIGN"]).sum()),
      "campaign_household_duplicate_assignments":int(assign.duplicated(["household_key","CAMPAIGN"]).sum()),
      "redemption_duplicate_keys":int(red.duplicated(["household_key","DAY","COUPON_UPC","CAMPAIGN"]).sum()),
      "coupon_unknown_campaign_rows":int((~coupon.CAMPAIGN.astype(str).isin(campaign_ids)).sum()),
      "assignment_unknown_campaign_rows":int((~assign.CAMPAIGN.astype(str).isin(campaign_ids)).sum()),
      "redemption_unknown_campaign_rows":int((~red.CAMPAIGN.astype(str).isin(campaign_ids)).sum()),
      "redemption_coupon_not_in_coupon_dimension_rows":int((~red.COUPON_UPC.astype(str).isin(coupon_ids)).sum()),
      "demographic_household_coverage_of_campaign_households":round(len(set(dem.household_key.astype(str))&campaign_hh)/len(campaign_hh),6) if campaign_hh else None}
    # Stream transaction table; retain counters and a systematic sample for quantiles.
    tx=root/"transaction_data.csv"; rows=0
    numeric={c:{"min":None,"max":None,"sum":0.0,"n":0,"zero":0,"negative":0,"invalid":0} for c in ["DAY","WEEK_NO","QUANTITY","SALES_VALUE","RETAIL_DISC","COUPON_DISC","COUPON_MATCH_DISC"]}
    ctr={k:Counter() for k in ["day","week","household","store","product"]}
    sample=[]; unmatched_prod=unmatched_hh=0; key_dups=0
    use=["household_key","BASKET_ID","DAY","PRODUCT_ID","QUANTITY","SALES_VALUE","STORE_ID","RETAIL_DISC","TRANS_TIME","WEEK_NO","COUPON_DISC","COUPON_MATCH_DISC"]
    for ch in pd.read_csv(tx,usecols=use,chunksize=a.chunksize,low_memory=False):
        if a.max_rows_per_file and rows>=a.max_rows_per_file: break
        if a.max_rows_per_file and rows+len(ch)>a.max_rows_per_file: ch=ch.iloc[:a.max_rows_per_file-rows]
        rows+=len(ch)
        for c,s in numeric.items():
            x=pd.to_numeric(ch[c],errors="coerce"); s["n"]+=int(x.notna().sum()); s["invalid"]+=int(x.isna().sum())
            if x.notna().any():
                lo,hi=float(x.min()),float(x.max()); s["min"]=lo if s["min"] is None else min(s["min"],lo); s["max"]=hi if s["max"] is None else max(s["max"],hi)
                s["sum"]+=float(x.sum()); s["zero"]+=int((x==0).sum()); s["negative"]+=int((x<0).sum())
        for c,k in [("DAY","day"),("WEEK_NO","week"),("household_key","household"),("STORE_ID","store"),("PRODUCT_ID","product")]:
            ctr[k].update(ch[c].astype(str).value_counts().to_dict())
        unmatched_prod+=int((~ch.PRODUCT_ID.astype(str).isin(prod_ids)).sum())
        unmatched_hh+=int((~ch.household_key.astype(str).isin(campaign_hh)).sum())
        key_dups+=int(ch.duplicated(["household_key","BASKET_ID","DAY","PRODUCT_ID","STORE_ID"]).sum())
        sample.append(ch.iloc[::20][["QUANTITY","SALES_VALUE","RETAIL_DISC","COUPON_DISC","COUPON_MATCH_DISC"]])
    samp=pd.concat(sample,ignore_index=True) if sample else pd.DataFrame()
    for s in numeric.values(): s["mean"]=s["sum"]/s["n"] if s["n"] else None; s.pop("sum")
    report["files"]["transaction_data.csv"]={"rows_profiled":rows,"file_rows_from_phase1_audit":2595732,"bytes":tx.stat().st_size,"sha256":sha256(tx),"columns":use}
    report["transaction_quality"]={"numeric":numeric,"sample_quantiles":{c:{str(q):float(samp[c].quantile(q)) for q in [0,.01,.05,.25,.5,.75,.95,.99,1]} for c in samp.columns},"distinct_households":len(ctr["household"]),"distinct_stores":len(ctr["store"]),"distinct_products":len(ctr["product"]),"product_dimension_unmatched_rows":unmatched_prod,"households_not_in_campaign_assignment_rows":unmatched_hh,"duplicate_transaction_grain_rows_within_chunks":key_dups}
    for k in ["day","week","household","store","product"]:
        pairs=ctr[k].most_common() if k in ["day","week"] else ctr[k].most_common(20)
        pd.DataFrame(pairs,columns=["key","transaction_rows"]).to_csv(out+Path(f"transactions_{k}_counts.csv"),index=False)
    # Stream the 36m-row product-store-week panel.
    cp=root/"causal_data.csv"; prows=missing_cells=dups=unmatched=0; pc={k:Counter() for k in ["display","mailer","WEEK_NO","STORE_ID","PRODUCT_ID"]}
    for ch in pd.read_csv(cp,chunksize=a.chunksize,low_memory=False):
        if a.max_rows_per_file and prows>=a.max_rows_per_file: break
        if a.max_rows_per_file and prows+len(ch)>a.max_rows_per_file: ch=ch.iloc[:a.max_rows_per_file-prows]
        prows+=len(ch); missing_cells+=int(ch.isna().sum().sum())
        dups+=int(ch.duplicated(["PRODUCT_ID","STORE_ID","WEEK_NO"]).sum())
        unmatched+=int((~ch.PRODUCT_ID.astype(str).isin(prod_ids)).sum())
        for c in pc: pc[c].update(ch[c].astype(str).value_counts().to_dict())
    report["files"]["causal_data.csv"]={"rows_profiled":prows,"file_rows_from_phase1_audit":36786524,"bytes":cp.stat().st_size,"sha256":sha256(cp)}
    report["causal_panel_quality"]={"missing_cells":missing_cells,"duplicate_product_store_week_rows_within_chunks":dups,"product_dimension_unmatched_rows":unmatched,"distinct_weeks":len(pc["WEEK_NO"]),"distinct_stores":len(pc["STORE_ID"]),"distinct_products":len(pc["PRODUCT_ID"]),"display_values":dict(pc["display"]),"mailer_values":dict(pc["mailer"])}
    for c in ["display","mailer","WEEK_NO"]:
        pd.DataFrame(pc[c].most_common(),columns=["value","rows"]).to_csv(out/f"causal_{c.lower()}_distribution.csv",index=False)
    for c in ["DEPARTMENT","COMMODITY_DESC","SUB_COMMODITY_DESC","BRAND"]:
        if c in prod: prod[c].fillna("<MISSING>").value_counts().head(50).rename_axis(c).reset_index(name="product_rows").to_csv(out/f"product_{c.lower()}_top50.csv",index=False)
    for c in dem.columns:
        if c!="household_key": dem[c].fillna("<MISSING>").value_counts().rename_axis(c).reset_index(name="households").to_csv(out/f"demographic_{c.lower()}.csv",index=False)
    report["warnings"]=[
      "No source rows were deleted, corrected, or deduplicated; findings are diagnostics only.",
      "Duplicate transaction and panel grain checks are chunk-local and may miss duplicates spanning chunk boundaries. Global uniqueness is not certified by this run.",
      "Household coverage against campaign assignments is descriptive; campaign assignment is not an expected customer master table.",
      "Transaction quantiles use a deterministic 1-in-20 sample; min/max, means, zero/negative counts and row counts are streamed over profiled rows.",
      "DAY and WEEK_NO are sequential indices; no calendar dates are inferred.",
      "SALES_VALUE is not contribution profit; the data do not provide a complete cost ledger.",
      "Campaign assignment and coupon redemption are observational; this EDA does not estimate causal effects, uplift, elasticity, CLV, or predictive performance.",
      "The initial Phase 1 audit reported 2,595,732 transaction rows and 36,786,524 causal panel rows. Compare profiled row counts with those totals to ensure full-file processing."
    ]
    (out/"eda_summary.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    # Diagnostic charts from count summaries.
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        for k,title in [("week","Transaction rows by week"),("day","Transaction rows by day")]:
            d=pd.read_csv(out/f"transactions_{k}_counts.csv"); d["x"]=pd.to_numeric(d.key,errors="coerce"); d=d.sort_values("x")
            fig,ax=plt.subplots(figsize=(10,4)); ax.plot(d.x,d.transaction_rows); ax.set(title=title,xlabel=f"{k.title()} index",ylabel="Rows"); fig.tight_layout(); fig.savefig(out/f"transactions_{k}.png",dpi=140); plt.close(fig)
        for k in ["display","mailer"]:
            d=pd.read_csv(out/f"causal_{k}_distribution.csv")
            fig,ax=plt.subplots(figsize=(8,4)); ax.bar(d.value.astype(str),d.rows); ax.set(title=f"{k.title()} value distribution",xlabel="Value",ylabel="Rows"); fig.tight_layout(); fig.savefig(out/f"causal_{k}.png",dpi=140); plt.close(fig)
    except ImportError:
        report["plot_warning"]="matplotlib unavailable; CSV outputs remain available."
    print(json.dumps({"output_dir":str(out),"transaction_rows_profiled":rows,"causal_rows_profiled":prows,"warnings":len(report["warnings"])},indent=2))

if __name__=="__main__": main()
