"""在项目根目录运行。从原始工作簿独立复算导出的表，任一数值不符即退出。"""
import argparse
from hashlib import file_digest
from pathlib import Path

import numpy as np
import pandas as pd
from pandas.testing import assert_frame_equal
from scipy.sparse import csr_matrix
from scipy.stats import binomtest


IDS = {"InvoiceNo": "string", "StockCode": "string", "CustomerID": "string"}
RULE_KEYS = ["antecedent", "consequent"]
METRICS = ["baskets", "antecedent_count", "consequent_count", "joint_count",
           "antecedent_support", "consequent_support", "support", "confidence", "lift"]
FIRST_HOLDOUT_DAY = pd.Timestamp("2011-11-10")
END_EXCLUSIVE = pd.Timestamp("2011-12-10")
ORIGINAL_SHA256 = "43465a06f2ccf7c8b5bd2892bc7defb52f97487934fe93b16ae4c3936424676d"


def compare(label, actual, expected, keys=()):
    """比较键集合、记录数与数值。保留 CSV 输出精度允许的微小舍入误差。"""
    columns = list(expected.columns)
    actual = actual[columns].copy()
    if keys:
        actual = actual.set_index(list(keys)).sort_index()
        expected = expected.set_index(list(keys)).sort_index()
        if not actual.index.is_unique or not expected.index.is_unique:
            raise AssertionError(f"{label} 存在重复键：{keys}")
    try:
        assert_frame_equal(actual, expected, check_dtype=False, check_index_type=False,
                           check_exact=False, rtol=1e-8, atol=1e-8)
    except AssertionError as error:
        raise AssertionError(f"{label} 复算不一致：\n{error}") from error


def verify_quality(raw, out):
    sample = pd.read_csv(out / "raw_sample.csv", dtype=IDS, parse_dates=["InvoiceDate"])
    compare("原始表首六行", sample, raw.head(6))
    sale = raw.loc[
        raw[["InvoiceNo", "StockCode"]].notna().all(axis=1)
        & ~raw.InvoiceNo.str.match(r"(?i)^C", na=False)
        & (raw["Quantity"] > 0) & (raw["UnitPrice"] > 0)
    ]
    # 复算约定来自实验口径：非商品费用、调整以及礼券前缀排除，其他编码保留。
    non_goods = r"(?i)^(?:POST|DOT|M|C2|BANK CHARGES|S|AMAZONFEE|B|GIFT_.*)$"
    goods = sale.loc[~sale.StockCode.str.fullmatch(non_goods, na=False)]
    clean = goods.drop_duplicates()
    stages = [("原始明细", raw), ("有效正向交易", sale), ("筛选商品", goods),
              ("去除完全重复行", clean), ("具名客户明细", clean.dropna(subset=["CustomerID"]))]
    stage_counts = pd.DataFrame(
        [(name, len(rows), rows.InvoiceNo.nunique(), rows.CustomerID.nunique()) for name, rows in stages],
        columns=["step", "rows", "invoices", "customers"],
    )
    compare("样本清洗步骤", pd.read_csv(out / "quality_steps.csv"), stage_counts, ["step"])
    fields = pd.DataFrame({
        "missing": raw.isna().sum(), "unique": raw.nunique(), "missing_rate": raw.isna().mean(),
        "clean_missing": clean.isna().sum(), "clean_missing_rate": clean.isna().mean(),
    }).rename_axis("field").reset_index()
    compare("原始与清洗后逐列统计", pd.read_csv(out / "field_quality.csv"), fields, ["field"])
    flags = {
        "取消发票": raw.InvoiceNo.str.match(r"(?i)^C", na=False),
        "数量非正": raw.Quantity <= 0, "单价为零": raw.UnitPrice == 0,
        "单价为负": raw.UnitPrice < 0, "完全重复的后续行": raw.duplicated(),
        "缺客户编号": raw.CustomerID.isna(), "缺商品描述": raw.Description.isna(),
    }
    expected_flags = pd.DataFrame(
        [(name, mask.sum(), mask.sum() / len(raw)) for name, mask in flags.items()],
        columns=["flag", "rows", "share"],
    )
    compare("原始质量标记", pd.read_csv(out / "quality_flags.csv"), expected_flags, ["flag"])
    return clean


def direct_counts(incidence, requested=None):
    """从稀疏的发票×商品矩阵相乘得到共购次数，与建模程序的集合求交实现独立。"""
    n_baskets = incidence.InvoiceNo.nunique()
    if requested is None:
        frequency = incidence.StockCode.value_counts()
        products = frequency.index[frequency * 100 >= n_baskets].sort_values()
    else:
        products = pd.Index(sorted(set(requested.antecedent) | set(requested.consequent)))
    subset = incidence.loc[incidence.StockCode.isin(products)]
    basket_index = pd.Index(incidence.InvoiceNo.unique())
    matrix = csr_matrix(
        (np.ones(len(subset), dtype=np.int32),
         (basket_index.get_indexer(subset.InvoiceNo), products.get_indexer(subset.StockCode))),
        shape=(n_baskets, len(products)),
    )
    cooccurrence = (matrix.T @ matrix).toarray()
    if requested is None:
        # 只比较共同支持度达到最小待验阈值的有向二项规则，去掉同一商品。
        mask = cooccurrence * 100 >= n_baskets
        np.fill_diagonal(mask, False)
        left, right = np.nonzero(mask)
    else:
        left = products.get_indexer(requested.antecedent)
        right = products.get_indexer(requested.consequent)
    joint = cooccurrence[left, right]
    left_count, right_count = cooccurrence[left, left], cooccurrence[right, right]
    summary = pd.DataFrame({
        "antecedent": products[left], "consequent": products[right], "baskets": n_baskets,
        "antecedent_count": left_count, "consequent_count": right_count, "joint_count": joint,
    })
    summary["antecedent_support"] = left_count / n_baskets
    summary["consequent_support"] = right_count / n_baskets
    summary["support"] = joint / n_baskets
    summary["confidence"] = summary.joint_count.div(summary.antecedent_count.replace(0, np.nan))
    summary["lift"] = summary.confidence.div(summary.consequent_support.replace(0, np.nan))
    return summary


def at_thresholds(frame, support_percent=1, confidence_percent=60):
    # 用整数比较作为阈值判断，避免恰好达到阈值的规则因浮点除法被舍去。
    eligible = frame.loc[(frame.joint_count * 100 >= frame.baskets * support_percent)
                         & (frame.joint_count * 100 >= frame.antecedent_count * confidence_percent)]
    passed = eligible.loc[eligible.joint_count * eligible.baskets >
                          eligible.antecedent_count.astype("int64") * eligible.consequent_count]
    return len(eligible), passed


def read_rules(out, filename):
    return pd.read_csv(out / filename, dtype={key: "string" for key in RULE_KEYS})


def verify_baskets(clean, out):
    incidence = clean[["InvoiceNo", "StockCode"]].drop_duplicates()
    full = direct_counts(incidence)
    _, passed = at_thresholds(full)
    compare("完整规则集合与全部度量", read_rules(out, "association_rules.csv"), passed, RULE_KEYS)
    tea = pd.DataFrame([("22697", "22699")], columns=RULE_KEYS)
    compare("茶杯碟计数与度量", read_rules(out, "association_tea_example.csv"),
            direct_counts(incidence, tea), RULE_KEYS)
    sensitivity = []
    n = incidence.InvoiceNo.nunique()
    for support in (1, 2, 20):
        for confidence in (60, 90):
            eligible, selected = at_thresholds(full, support, confidence)
            sensitivity.append((support / 100, confidence / 100, (n * support + 99) // 100,
                                eligible, len(selected)))
    expected = pd.DataFrame(sensitivity, columns=["min_support", "min_confidence", "min_joint_count",
                                                  "rules_before_lift", "rules_after_lift_gt_1"])
    compare("阈值敏感性", pd.read_csv(out / "association_sensitivity.csv"), expected,
            ["min_support", "min_confidence"])
    invoice_dates = clean.groupby("InvoiceNo").InvoiceDate.agg(["min", "max"])
    train_ids = invoice_dates.index[invoice_dates["max"] < FIRST_HOLDOUT_DAY]
    test_ids = invoice_dates.index[(invoice_dates["min"] >= FIRST_HOLDOUT_DAY)
                                   & (invoice_dates["max"] < END_EXCLUSIVE)]
    _, trained = at_thresholds(direct_counts(incidence.loc[incidence.InvoiceNo.isin(train_ids)]))
    tested = direct_counts(incidence.loc[incidence.InvoiceNo.isin(test_ids)], trained[RULE_KEYS])
    _, test_pass = at_thresholds(tested)
    tested["holdout_pass"] = tested.index.isin(test_pass.index)
    combined = trained.rename(columns={c: f"train_{c}" for c in METRICS}).merge(
        tested.rename(columns={c: f"holdout_{c}" for c in METRICS}), on=RULE_KEYS, validate="one_to_one",
    )
    compare("训练集独立选出的规则与留出期度量", read_rules(out, "association_holdout.csv"),
            combined, RULE_KEYS)
    print(f"购物篮复核通过：{n:,} 张发票、{len(passed)} 条全期规则；"
          f"{len(trained)} 条前期规则中 {len(test_pass)} 条在留出期达标。")


def historical_rfm(known, reference_date):
    """从参考日期之前的具名商品发票逐层聚合，保留真实天数、单数与英镑。"""
    history = known.loc[known.InvoiceDate < reference_date].copy()
    history["gross_gbp"] = history.Quantity * history.UnitPrice
    invoices = history.groupby(["CustomerID", "InvoiceNo"]).agg(
        date=("InvoiceDate", "max"), value=("gross_gbp", "sum"),
    )
    customers = invoices.groupby("CustomerID").agg(
        last=("date", "max"), frequency=("date", "size"), monetary=("value", "sum"),
    )
    customers["recency_days"] = (reference_date - customers.pop("last").dt.normalize()).dt.days
    return customers.rename(columns={"monetary": "monetary_gbp"})


def verify_customer_groups(labeled, out):
    """按已发布的簇归属汇总真实后续购买人数，并用 SciPy 独立计算 Wilson 区间。"""
    groups = labeled.groupby("cluster").agg(customers=("repurchased", "size"),
                                            repurchasers=("repurchased", "sum")).reset_index()
    groups["repurchase_rate"] = groups.repurchasers / groups.customers
    holdout = pd.read_csv(out / "cluster_holdout.csv")
    compare("分群留出期人数及复购率", holdout, groups, ["cluster"])
    actual = holdout.set_index("cluster")
    for group in groups.itertuples(index=False):
        interval = binomtest(group.repurchasers, group.customers).proportion_ci(
            confidence_level=.95, method="wilson",
        )
        np.testing.assert_allclose(
            actual.loc[group.cluster, ["ci_low", "ci_high"]], [interval.low, interval.high],
            rtol=0, atol=2e-6, err_msg=f"群 {group.cluster} 的 95% Wilson 区间",
        )
    profiles = groups[["cluster", "customers"]].copy()
    profiles["share"] = profiles.customers / len(labeled)
    grouped_rfm = labeled.groupby("cluster")[["recency_days", "frequency", "monetary_gbp"]]
    profiles = profiles.join(grouped_rfm.mean().add_suffix("_mean"), on="cluster")
    profiles = profiles.join(grouped_rfm.median().add_suffix("_median"), on="cluster")
    compare("画像人数、占比与 RFM 均值、中位数", pd.read_csv(out / "cluster_profiles.csv"),
            profiles, ["cluster"])


def verify_cross_sell(known, labeled, out):
    teas = known.loc[known.StockCode.isin(["22697", "22699"])].copy()
    history = teas.InvoiceDate < FIRST_HOLDOUT_DAY
    teas["green_before"] = history & teas.StockCode.eq("22697")
    teas["rose_before"] = history & teas.StockCode.eq("22699")
    teas["rose_after"] = ~history & (teas.InvoiceDate < END_EXCLUSIVE) & teas.StockCode.eq("22699")
    flags = teas.groupby("CustomerID")[["green_before", "rose_before", "rose_after"]].any()
    pool = flags.loc[flags.green_before & ~flags.rose_before].join(labeled.set_index("CustomerID").cluster)
    expected = pool.groupby("cluster").agg(eligible=("rose_after", "size"), buyers_next30d=("rose_after", "sum"))
    expected = expected.reindex(labeled.cluster.unique(), fill_value=0).reset_index()
    expected["observed_rate"] = expected.buyers_next30d / expected.eligible.replace(0, np.nan)
    compare("茶杯碟交叉销售候选人及后续购买", pd.read_csv(out / "cross_sell_cohort.csv"),
            expected, ["cluster"])
    print(f"交叉销售复核通过：{len(pool)} 名历史候选人，后续 {pool.rose_after.sum()} 人购买玫瑰款。")


def verify_frozen_assignments(history, current, current_file, out):
    features = ["recency_days", "frequency", "monetary_gbp"]
    # 冻结训练期尺度。坐标原点在距离差中相消，只需除以各列训练标准差。
    scale = np.log1p(history[features]).std(ddof=0).replace(0, 1).to_numpy()
    profiles = pd.read_csv(out / "cluster_profiles.csv").sort_values("cluster")
    centers = np.log1p(profiles[[f + "_center" for f in features]].to_numpy())
    values = np.log1p(current[features].to_numpy())
    distances = np.linalg.norm((values[:, None, :] - centers) / scale, axis=2)
    assignments = current[["CustomerID"]].copy()
    assignments["cluster"] = profiles.cluster.to_numpy()[distances.argmin(axis=1)]
    compare("按冻结模型中心与训练尺度分配期末客户", current_file, assignments, ["CustomerID"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("results"), help="待核验的结果目录")
    args = parser.parse_args()
    workbook = Path("Online Retail.xlsx")
    with workbook.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != ORIGINAL_SHA256:
            raise ValueError("请从项目根目录运行，并使用实验记录中的原始 UCI 工作簿。")
    raw = pd.read_excel(workbook, dtype=IDS, sheet_name="Online Retail")
    clean = verify_quality(raw, args.output)
    print(f"质量表与原始样例复核通过：{len(raw):,} 条原始明细、{len(clean):,} 条商品明细。")
    verify_baskets(clean, args.output)
    known = clean.dropna(subset=["CustomerID"])
    expected = historical_rfm(known, FIRST_HOLDOUT_DAY).reset_index()
    window = known.InvoiceDate.between(FIRST_HOLDOUT_DAY, END_EXCLUSIVE, inclusive="left")
    expected["repurchased"] = expected.CustomerID.isin(known.loc[window, "CustomerID"])
    actual = pd.read_csv(args.output / "cluster_customers.csv", dtype={"CustomerID": "string"})
    compare("逐客户训练期 RFM 和留出期复购标记", actual, expected, ["CustomerID"])
    labeled = expected.merge(actual[["CustomerID", "cluster"]], on="CustomerID", validate="one_to_one")
    if labeled.cluster.isna().any():
        raise ValueError("客户明细中缺少簇编号。")
    verify_customer_groups(labeled, args.output)
    verify_cross_sell(known, labeled, args.output)
    current = historical_rfm(known, END_EXCLUSIVE).reset_index()
    current["new_since_cutoff"] = ~current.CustomerID.isin(expected.CustomerID)
    current_file = pd.read_csv(args.output / "cluster_current_customers.csv", dtype={"CustomerID": "string"})
    compare("期末客户 RFM 与新增客户标记", current_file, current, ["CustomerID"])
    verify_frozen_assignments(expected, current, current_file, args.output)
    print(f"客户复核通过：{len(expected):,} 人的 RFM、{expected.repurchased.sum():,} 名复购客户、"
          f"{labeled.cluster.nunique()} 组画像及 Wilson 区间，期末客户 {len(current):,} 人。")


if __name__ == "__main__":
    main()
