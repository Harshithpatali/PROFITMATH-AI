#!/usr/bin/env python3
"""Read-only structural audit for dunnhumby Complete Journey CSV files."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import pandas as pd

EXPECTED = {
    "transaction_data.csv": {"household_key","BASKET_ID","DAY","PRODUCT_ID","QUANTITY","SALES_VALUE","STORE_ID","RETAIL_DISC","TRANS_TIME","WEEK_NO","COUPON_DISC","COUPON_MATCH_DISC"},
    "product.csv": {"PRODUCT_ID"},
    "hh_demographic.csv": {"household_key"},
    "campaign_desc.csv": {"CAMPAIGN","START_DAY","END_DAY"},
    "campaign_table.csv": {"household_key","CAMPAIGN"},
    "coupon.csv": {"COUPON_UPC","CAMPAIGN"},
    "coupon_redempt.csv": {"household_key","DAY","COUPON_UPC","CAMPAIGN"},
    "causal_data.csv": {"PRODUCT_ID","STORE_ID","WEEK_NO"},
}
def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024), b""): h.update(chunk)
    return h.hexdigest()
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--data-dir",default="data/raw")
    ap.add_argument("--output",default="reports/phase1_data_audit.json")
    a=ap.parse_args()
    root=Path(a.data_dir); report={"dataset":"dunnhumby The Complete Journey","files":{},"missing_files":[],"warnings":[]}
    for name,required in EXPECTED.items():
        p=root/name
        if not p.exists():
            report["missing_files"].append(name); continue
        try:
            df=pd.read_csv(p,low_memory=False)
            e={"bytes":p.stat().st_size,"sha256":digest(p),"rows":len(df),"columns":list(df.columns),
               "missing_required_columns":sorted(required-set(df.columns)),
               "duplicate_full_rows":int(df.duplicated().sum()),
               "missing_values_by_column":{str(k):int(v) for k,v in df.isna().sum().items() if int(v)>0}}
            if name=="transaction_data.csv":
                e["numeric_ranges"]={}
                for col in ["DAY","QUANTITY","SALES_VALUE","WEEK_NO"]:
                    if col in df:
                        x=pd.to_numeric(df[col],errors="coerce")
                        e["numeric_ranges"][col]={"min":None if x.dropna().empty else float(x.min()),
                            "median":None if x.dropna().empty else float(x.median()),
                            "max":None if x.dropna().empty else float(x.max()),"invalid_or_missing":int(x.isna().sum())}
            report["files"][name]=e
        except Exception as exc: report["files"][name]={"read_error":repr(exc)}
    if report["missing_files"]: report["warnings"].append("Expected files are missing; verify archive completeness and filenames.")
    report["warnings"].append("Structural audit only; not a causal-identification or analytical approval.")
    out=Path(a.output); out.parent.mkdir(parents=True,exist_ok=True); out.write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps({"output":str(out),"present":list(report["files"]),"missing":report["missing_files"],"warnings":report["warnings"]},indent=2))
if __name__=="__main__": main()
