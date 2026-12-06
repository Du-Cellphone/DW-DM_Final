"""交易审计。每次从原始 Excel 建立质量表，返回商品销售明细。"""
from hashlib import file_digest
from pathlib import Path

import pandas as pd

SOURCE_SHA256 = "43465a06f2ccf7c8b5bd2892bc7defb52f97487934fe93b16ae4c3936424676d"
COLUMNS = ["InvoiceNo", "StockCode", "Description", "Quantity", "InvoiceDate", "UnitPrice", "CustomerID", "Country"]
ADMIN_CODES = {"POST", "DOT", "M", "C2", "BANK CHARGES", "S", "AMAZONFEE", "B"}


def export(frame, out, name):
    frame.to_csv(out / name, index=False, encoding="utf-8-sig", float_format="%.10g")


def read_source(path: Path):
    with path.open("rb") as stream:
        digest = file_digest(stream, "sha256").hexdigest()
    if digest != SOURCE_SHA256:
        raise ValueError(f"输入与本实验使用的 UCI 原始文件不一致。SHA-256 = {digest}")
    raw = pd.read_excel(path, sheet_name="Online Retail", dtype={k: "string" for k in ["InvoiceNo", "StockCode", "CustomerID"]})
    if list(raw.columns) != COLUMNS:
        raise ValueError("原始表的字段或顺序已改变")
    return raw


def summarize_stage(step, frame):
    return {"step": step, "rows": len(frame), "invoices": int(frame.InvoiceNo.nunique()),
            "customers": int(frame.CustomerID.nunique())}


def audit(raw, out: Path):
    """逐级筛选。对购物篮保留匿名购买，对金额采用正向商品销售额。"""
    n = len(raw)
    fields = pd.DataFrame({"field": raw.columns, "missing": raw.isna().sum().values,
                           "missing_rate": raw.isna().mean().values, "unique": raw.nunique().values})
    duplicate = raw.duplicated()
    cancel = raw.InvoiceNo.str.upper().str.startswith("C", na=False)
    flags = {
        "取消发票": cancel, "数量非正": raw.Quantity.le(0), "单价为零": raw.UnitPrice.eq(0),
        "单价为负": raw.UnitPrice.lt(0), "完全重复的后续行": duplicate,
        "缺客户编号": raw.CustomerID.isna(), "缺商品描述": raw.Description.isna(),
    }
    identifiers = raw.InvoiceNo.notna() & raw.StockCode.notna()
    sales = raw.loc[identifiers & ~cancel & raw.Quantity.gt(0) & raw.UnitPrice.gt(0)]
    codes = sales.StockCode.str.upper()
    excluded = codes.isin(ADMIN_CODES) | codes.str.startswith("GIFT_")
    admin = sales.loc[excluded].groupby(["StockCode","Description"], dropna=False).size().reset_index(name="rows")
    goods = sales.loc[~excluded]
    clean = goods.drop_duplicates().copy()
    known = clean.loc[clean.CustomerID.notna()]
    steps = [summarize_stage(label, frame) for label, frame in [
        ("原始明细", raw), ("有效正向交易", sales), ("筛选商品", goods),
        ("去除完全重复行", clean), ("具名客户明细", known)]]
    fields["clean_missing"] = clean.isna().sum().values
    fields["clean_missing_rate"] = clean.isna().mean().values
    export(fields, out, "field_quality.csv")
    export(pd.DataFrame(steps), out, "quality_steps.csv")
    export(pd.DataFrame([{"flag": name, "rows": int(mask.sum()), "share": float(mask.mean())}
                         for name, mask in flags.items()]), out, "quality_flags.csv")
    export(admin, out, "admin_codes.csv")
    export(raw.head(6), out, "raw_sample.csv")
    # 比较纳入与未纳入客户建模的订单，判断匿名缺失可能带来的代表性差异。
    orders = clean.assign(has_id=clean.CustomerID.notna(), line_gbp=clean.Quantity*clean.UnitPrice)
    orders = orders.groupby("InvoiceNo").agg(any_id=("has_id","any"), all_ids=("has_id","all"),
                                             products=("StockCode","nunique"), gross=("line_gbp","sum"))
    order_type = orders["all_ids"].map({True:"具名", False:"匿名"})
    order_type.loc[orders.any_id & ~orders.all_ids] = "部分具名"
    coverage = orders.groupby(order_type.rename("customer_id_status")).agg(
        invoices=("gross","size"), median_distinct_products=("products","median"),
        median_order_gbp=("gross","median"), total_gross_gbp=("gross","sum"))
    export(coverage.reset_index(), out, "customer_id_coverage.csv")
    distribution = raw[["Quantity", "UnitPrice"]].describe(percentiles=[.01,.25,.5,.75,.99]).T.rename_axis("field").reset_index()
    export(distribution, out, "raw_numeric_distribution.csv")

    # 查证最大销量的几行是否存在同客、同货、同量价的后续反向记录。
    examples = []
    credits = raw.loc[cancel & raw.Quantity.lt(0)]
    for row in clean.nlargest(5, "Quantity").itertuples():
        matches = credits.loc[credits.CustomerID.eq(row.CustomerID) & credits.StockCode.eq(row.StockCode)
                              & credits.UnitPrice.eq(row.UnitPrice) & credits.Quantity.eq(-row.Quantity)
                              & credits.InvoiceDate.ge(row.InvoiceDate)].sort_values("InvoiceDate")
        examples.append({"invoice": row.InvoiceNo, "code": row.StockCode, "quantity": row.Quantity,
                         "unit_price": row.UnitPrice, "sale_date": row.InvoiceDate,
                         "later_matching_credit": "" if matches.empty else matches.InvoiceNo.iloc[0]})
    export(pd.DataFrame(examples), out, "extreme_sales.csv")
    return clean, {
        "raw_rows": n, "fields": len(raw.columns), "source_sha256": SOURCE_SHA256,
        "start_date": str(raw.InvoiceDate.min().date()), "end_date": str(raw.InvoiceDate.max().date()),
        "raw_customers": int(raw.CustomerID.nunique()), "raw_invoices": int(raw.InvoiceNo.nunique()),
        "unique_stock_codes": int(raw.StockCode.nunique()), "missing_customer": int(raw.CustomerID.isna().sum()),
        "missing_description": int(raw.Description.isna().sum()), "exact_duplicates": int(duplicate.sum()),
        "reference_rows": len(sales), "reference_invoices": int(sales.InvoiceNo.nunique()),
        "reference_customers": int(sales.CustomerID.nunique()), "clean_rows": len(clean),
        "clean_invoices": int(clean.InvoiceNo.nunique()), "clean_customers": int(known.CustomerID.nunique()),
        "known_rows": len(known), "known_invoices": int(known.InvoiceNo.nunique()),
        "admin_rows_removed": int(excluded.sum()), "duplicate_rows_removed": len(goods)-len(clean),
        "gross_amount_gbp": round(float((clean.Quantity*clean.UnitPrice).sum()), 2),
        "gross_before_dedup_gbp": round(float((goods.Quantity*goods.UnitPrice).sum()), 2),
    }
