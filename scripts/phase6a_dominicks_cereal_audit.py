from __future__ import annotations
import argparse, csv, hashlib, json, math, zipfile
from datetime import date, timedelta
from pathlib import Path
import duckdb

def q(p):
    return "'" + str(p.resolve()).replace("'", "''") + "'"

def sha(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
    return h.hexdigest()

def prepare_upc_csv_for_duckdb(source:Path, normalized:Path):
    """Transcode legacy single-byte UPC text to UTF-8 without dropping any CSV rows."""
    raw=source.read_bytes()
    if raw.startswith(b"\\xef\\xbb\\xbf"):
        text=raw.decode("utf-8-sig")
        detected="utf-8-sig"
    else:
        try:
            raw.decode("utf-8")
            return source,"utf-8"
        except UnicodeDecodeError:
            try:
                text=raw.decode("cp1252")
                detected="windows-1252"
            except UnicodeDecodeError:
                # Latin-1 maps every possible byte, so this fallback is lossless.
                text=raw.decode("latin-1")
                detected="latin-1"
    with normalized.open("w",encoding="utf-8",newline="") as stream:
        stream.write(text)
    return normalized,detected

def run(movement_zip:Path, upc_csv:Path, out:Path, memory="4GB", threads=2):
    if not movement_zip.is_file() or movement_zip.stat().st_size==0: raise ValueError("Missing official wcer.zip")
    if not upc_csv.is_file() or upc_csv.stat().st_size==0: raise ValueError("Missing official upccer.csv")
    out.mkdir(parents=True,exist_ok=True)
    extracted=out/"extracted"; extracted.mkdir(exist_ok=True)
    with zipfile.ZipFile(movement_zip) as zf:
        csvs=[n for n in zf.namelist() if n.lower().endswith(".csv")]
        if len(csvs)!=1: raise ValueError("Expected exactly one CSV in wcer.zip; found "+str(csvs[:10]))
        with zf.open(csvs[0]) as src,(extracted/"wcer.csv").open("wb") as dst:
            while True:
                block=src.read(8*1024*1024)
                if not block: break
                dst.write(block)
    movement=extracted/"wcer.csv"
    temp=out/"duckdb_tmp"; temp.mkdir(exist_ok=True)
    con=duckdb.connect()
    con.execute(f"SET memory_limit='{memory}'")
    con.execute(f"SET threads={int(threads)}")
    con.execute("SET preserve_insertion_order=false")
    con.execute(f"SET temp_directory={q(temp)}")
    con.execute(f"CREATE VIEW mv_raw AS SELECT * FROM read_csv_auto({q(movement)},header=true,sample_size=-1)")
    upc_for_query,upc_text_encoding=prepare_upc_csv_for_duckdb(upc_csv,extracted/"upccer_utf8.csv")
    con.execute(f"CREATE VIEW upc_raw AS SELECT * FROM read_csv_auto({q(upc_for_query)},header=true,sample_size=-1)")
    mc={r[0].lower():r[0] for r in con.execute("DESCRIBE mv_raw").fetchall()}
    uc={r[0].lower():r[0] for r in con.execute("DESCRIBE upc_raw").fetchall()}
    required={"store","upc","week","move","price","profit","sale","ok"}
    if required-set(mc): raise ValueError("Movement schema missing: "+", ".join(sorted(required-set(mc))))
    quantity_key = "qu" if "qu" in mc else ("qty" if "qty" in mc else None)
    if quantity_key is None: raise ValueError("Movement schema missing bundle-quantity field QU (or legacy QTY)")
    if "upc" not in uc: raise ValueError("UPC descriptor file has no UPC key")
    def col(d,k): return '"'+d[k].replace('"','""')+'"'
    extra=[f"u.{col(uc,k)} AS {k}" for k in ["com_code","commodity","nitem","descrip","description","size","case"] if k in uc]
    extra_sql=","+",".join(extra) if extra else ""
    con.execute(f"""CREATE TABLE movement AS SELECT
      try_cast({col(mc,'store')} AS BIGINT) store,
      try_cast({col(mc,'upc')} AS BIGINT) upc,
      try_cast({col(mc,'week')} AS INTEGER) week_no,
      try_cast({col(mc,'move')} AS DOUBLE) movement_units,
      try_cast({col(mc,'price')} AS DOUBLE) price,
      try_cast({col(mc,quantity_key)} AS DOUBLE) qty,
      try_cast({col(mc,'profit')} AS DOUBLE) profit,
      nullif(trim(cast({col(mc,'sale')} AS VARCHAR)),'') sale_code,
      try_cast({col(mc,'ok')} AS INTEGER) ok
      FROM mv_raw""")
    con.execute(f"CREATE TABLE products AS SELECT try_cast({col(uc,'upc')} AS BIGINT) upc{extra_sql} FROM upc_raw u")
    duplicates=con.execute("SELECT count(*) FROM (SELECT upc FROM products GROUP BY upc HAVING count(*)>1)").fetchone()[0]
    if duplicates: raise ValueError(f"UPC key is not unique: {duplicates} duplicate keys")
    upc_row_count=con.execute("SELECT count(*) FROM products").fetchone()[0]
    upc_distinct_count=con.execute("SELECT count(DISTINCT upc) FROM products").fetchone()[0]
    con.execute("CREATE TABLE joined AS SELECT m.*,p.upc AS matched_upc,p.* EXCLUDE(upc) FROM movement m LEFT JOIN products p USING(upc)")
    cur=con.execute("""SELECT count(*) movement_rows,count(DISTINCT store) stores,count(DISTINCT upc) upcs,
      count(DISTINCT week_no) week_count,min(week_no) first_week,max(week_no) last_week,
      count(*) FILTER(WHERE ok=1) ok_valid_rows,count(*) FILTER(WHERE ok=0) ok_suspect_rows,
      count(*) FILTER(WHERE ok IS NULL) ok_missing_rows,
      count(*) FILTER(WHERE movement_units IS NULL) missing_move_rows,
      count(*) FILTER(WHERE price IS NULL OR price<=0) invalid_price_rows,
      count(*) FILTER(WHERE qty IS NULL OR qty<=0) invalid_bundle_qty_rows,
      count(*) FILTER(WHERE sale_code IS NULL) sale_blank_rows,
      count(*) FILTER(WHERE sale_code IS NOT NULL) sale_marked_rows,
      count(*) FILTER(WHERE matched_upc IS NULL) unmatched_upc_rows,
      sum(price*movement_units/nullif(qty,0)) FILTER(WHERE ok=1 AND movement_units IS NOT NULL AND price>0 AND qty>0) dataset_sales_dollars,
      sum(price*movement_units/nullif(qty,0)*profit/100) FILTER(WHERE ok=1 AND movement_units IS NOT NULL AND price>0 AND qty>0 AND profit IS NOT NULL) dataset_gross_profit_dollars
      FROM joined""")
    inventory=dict(zip([x[0] for x in cur.description],cur.fetchone()))
    inventory["weeks"]=inventory.pop("week_count")
    if inventory["first_week"]!=1 or inventory["last_week"]!=399:
        raise ValueError(f"Unexpected WEEK coverage {inventory['first_week']}–{inventory['last_week']}; Kilts manual documents 1–399")
    if int(inventory["stores"] or 0)<60: raise ValueError("Unexpectedly low store coverage in wcer")
    sale_rows=con.execute("SELECT coalesce(sale_code,'<blank>'),count(*) FROM joined GROUP BY 1 ORDER BY 1").fetchall()
    con.execute("""CREATE TABLE eligible_prices AS SELECT * FROM joined
      WHERE ok=1 AND store IS NOT NULL AND upc IS NOT NULL AND week_no IS NOT NULL AND price>0 AND qty>0""")
    con.execute("""CREATE TABLE upc_week_ref AS
      SELECT upc,week_no,median(price) upc_week_cross_store_median
      FROM eligible_prices GROUP BY upc,week_no""")
    con.execute("""CREATE TABLE relative_prices AS
      SELECT e.store,e.upc,e.week_no,e.sale_code,e.price/r.upc_week_cross_store_median relative_price
      FROM eligible_prices e JOIN upc_week_ref r USING(upc,week_no)
      WHERE r.upc_week_cross_store_median>0""")
    con.execute("""CREATE TABLE store_week_index AS
      SELECT store,week_no,count(*) observed_upc_rows,median(relative_price) median_relative_price_index,
      quantile_cont(relative_price,.25) p25_relative_price_index,
      quantile_cont(relative_price,.75) p75_relative_price_index,
      median(relative_price) FILTER(WHERE sale_code IS NULL) unmarked_sale_relative_price_index,
      count(*) FILTER(WHERE sale_code IS NULL) unmarked_sale_rows,
      count(*) FILTER(WHERE sale_code IS NOT NULL) marked_sale_rows
      FROM relative_prices GROUP BY store,week_no""")
    store_week_path=out/"phase6a_cereal_store_week_price_index.csv"
    con.execute(f"COPY(SELECT * FROM store_week_index ORDER BY week_no,store) TO {q(store_week_path)} (HEADER,DELIMITER ',')")
    week_cur=con.execute("""SELECT week_no,count(*) stores_with_data,
      median(median_relative_price_index) across_store_median_index,
      quantile_cont(median_relative_price_index,.1) p10_store_index,
      quantile_cont(median_relative_price_index,.9) p90_store_index,
      count(*) FILTER(WHERE median_relative_price_index<.95) stores_below_095,
      count(*) FILTER(WHERE median_relative_price_index BETWEEN .95 AND 1.05) stores_between_095_105,
      count(*) FILTER(WHERE median_relative_price_index>1.05) stores_above_105,
      median(unmarked_sale_relative_price_index) unmarked_sale_median_index
      FROM store_week_index GROUP BY week_no ORDER BY week_no""")
    week_cols=[x[0] for x in week_cur.description]; week_rows=week_cur.fetchall()
    week_screen_path=out/"phase6a_cereal_weekly_price_dispersion.csv"
    with week_screen_path.open("w",newline="",encoding="utf-8") as f:
        w=csv.writer(f); w.writerow(week_cols); w.writerows(week_rows)
    store_week_rows=con.execute("SELECT count(*) FROM store_week_index").fetchone()[0]
    con.close()
    first=date(1989,9,14)
    week_decode_path=out/"phase6a_cereal_week_decode.csv"
    with week_decode_path.open("w",newline="",encoding="utf-8") as f:
        w=csv.writer(f); w.writerow(["week_no","week_start","week_end"])
        for n in range(1,400):
            d=first+timedelta(days=7*(n-1)); w.writerow([n,d.isoformat(),(d+timedelta(days=6)).isoformat()])
    def jsonable(x):
        if isinstance(x,float) and not math.isfinite(x): return None
        if hasattr(x,"item"): return x.item()
        return x
    inventory={k:jsonable(v) for k,v in inventory.items()}
    result={
      "phase":"6A","version":"1.0.0",
      "source":{"provider":"University of Chicago Booth Kilts Center for Marketing",
        "category":"cer — ready-to-eat breakfast cereals; hot cereals are in the separate oat category",
        "movement_file":"wcer.zip","upc_file":"upccer.csv",
        "movement_sha256":sha(movement_zip),"upc_sha256":sha(upc_csv),
        "manual_reference":{"expected_upcs":490,"expected_movement_observations":6417055,"first_week":1,"last_week":399}},
      "upc_inventory":{"rows":int(upc_row_count),"unique_upcs":int(upc_distinct_count),
        "text_encoding":upc_text_encoding,"normalized_to_utf8":upc_for_query!=upc_csv},
      "movement_inventory":inventory,
      "sale_code_counts":[{"sale_code":r[0],"rows":int(r[1])} for r in sale_rows],
      "calendar":{"week_1_start":"1989-09-14","week_1_end":"1989-09-20",
        "week_399_start":"1997-05-01","week_399_end":"1997-05-07",
        "source":"Kilts Center Dominick's Data Manual, Week's Decode Table"},
      "price_support_screen":{"grain":"STORE × WEEK",
        "definition":"For each UPC-week_no, divide each store's observed price by the cross-store median for that UPC-week_no; aggregate the ratios by store-week_no.",
        "valid_rows":"OK=1, positive price and positive bundle quantity. Missing movement records are not converted into zero.",
        "sale_field_warning":"SALE codes B/C/S mark a recorded promotion, but a blank SALE does not prove no promotion occurred.",
        "unmarked_sale_subset":"Reported separately; not interpreted as a verified non-promotion subset.",
        "store_week_rows":int(store_week_rows),"weekly_summary_rows":len(week_rows),
        "interpretation":"Descriptive price-history screen only. No store treatment labels or experimental weeks are inferred here."},
      "experiment_evidence":{"published_design":"Study 1 randomly assigned stores to pricing conditions separately within each category; ready-to-eat cereal is one of the 19 categories.",
        "published_test_duration":"At least 16 weeks; the paper uses the 26 weeks immediately preceding test start as baseline.",
        "public_movement_schema_has_assignment_field":False,"original_assignment_roster_verified":False,
        "exact_experiment_week_window_verified":False,"price_history_reconstruction_started":False},
      "gates":{"official_files_acquired":True,"randomization_roster_verified":False,
        "exact_experiment_weeks_verified":False,"causal_effect_estimation_approved":False,
        "raw_data_public_redistribution_approved":False},
      "outputs":["phase6a_dominicks_cereal_source_audit.json",store_week_path.name,
        week_screen_path.name,week_decode_path.name],
      "decision":"Official Dominick's cereal files acquired and screened. The source has a documented WEEK calendar, but the public movement schema does not expose the original randomization roster. Continue with price-history change-window diagnostics; inferred price exposure must not be described as original assignment without corroboration."
    }
    (out/"phase6a_dominicks_cereal_source_audit.json").write_text(json.dumps(result,indent=2,allow_nan=False),encoding="utf-8")
    return result


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--movement-zip",default="data/phase6a/wcer.zip")
    p.add_argument("--upc-csv",default="data/phase6a/upccer.csv")
    p.add_argument("--output-dir",default="reports/phase6a")
    p.add_argument("--memory-limit",default="4GB")
    p.add_argument("--threads",type=int,default=2)
    a=p.parse_args()
    print(json.dumps(run(Path(a.movement_zip),Path(a.upc_csv),Path(a.output_dir),a.memory_limit,a.threads),indent=2,allow_nan=False))


if __name__=="__main__":
    main()