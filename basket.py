"""Apriori 购物篮分析：从频繁单项集生成二项候选，再生成单品到单品的规则。"""

from itertools import combinations
from pathlib import Path

import pandas as pd


MIN_SUPPORT_PERCENT = 1
MIN_CONFIDENCE_PERCENT = 60
TEA_PAIR = ("22697", "22699")
METRICS = [
    "baskets", "antecedent_count", "consequent_count", "joint_count",
    "antecedent_support", "consequent_support", "support", "confidence", "lift",
]
RULE_COLUMNS = [
    "antecedent", "antecedent_name", "consequent", "consequent_name", *METRICS,
]


def _product_names(lines):
    """各编码以出现次数最多的非空名称展示，同频时按名称排序。"""
    descriptions = lines[["StockCode", "Description"]].dropna().copy()
    descriptions["Description"] = descriptions["Description"].str.strip()
    descriptions = descriptions.loc[descriptions["Description"].ne("")]
    counts = descriptions.value_counts().rename("rows").reset_index()
    preferred = counts.sort_values(["rows", "Description"], ascending=[False, True])
    return preferred.drop_duplicates("StockCode").set_index("StockCode")["Description"].to_dict()


def _invoice_sets(items):
    """垂直索引保存每种商品出现在哪些发票中，集合交集给出共购发票数。"""
    return items.groupby("StockCode", sort=False)["InvoiceNo"].agg(set).to_dict()


def _metrics(baskets, antecedent_count, consequent_count, joint_count):
    conf = joint_count / antecedent_count if antecedent_count else None
    lift = (joint_count * baskets / (antecedent_count * consequent_count)
            if antecedent_count and consequent_count else None)
    return {
        "baskets": baskets, "antecedent_count": antecedent_count,
        "consequent_count": consequent_count, "joint_count": joint_count,
        "antecedent_support": antecedent_count / baskets if baskets else None,
        "consequent_support": consequent_count / baskets if baskets else None,
        "support": joint_count / baskets if baskets else None, "confidence": conf,
        "lift": lift,
    }


def _apriori_pairs(index, baskets, names):
    # L1 先删去不可能出现在频繁二项集中的商品，再自连接生成候选 C2。
    frequent = sorted(code for code, ids in index.items()
                      if 100 * len(ids) >= MIN_SUPPORT_PERCENT * baskets)
    rules = []
    for a, b in combinations(frequent, 2):
        a_count, b_count = len(index[a]), len(index[b])
        joint = len(index[a] & index[b])
        if 100 * joint < MIN_SUPPORT_PERCENT * baskets:
            continue
        # 频繁二项集 L2 中的每一对商品给出两个方向，二者置信度可以不同。
        for left, right, left_count, right_count in ((a, b, a_count, b_count),
                                                     (b, a, b_count, a_count)):
            rules.append({
                "antecedent": left, "antecedent_name": names.get(left, left),
                "consequent": right, "consequent_name": names.get(right, right),
                **_metrics(baskets, left_count, right_count, joint),
            })
    return pd.DataFrame(rules, columns=RULE_COLUMNS)


def _rule_masks(rules, support_percent, confidence_percent):
    # 使用整数计数判断边界；阈值在规则表中显示为小数比例。
    eligible = (
        (rules["joint_count"] * 100 >= rules["baskets"] * support_percent)
        & (rules["joint_count"] * 100 >= rules["antecedent_count"] * confidence_percent)
    )
    positive_lift = (rules["joint_count"] * rules["baskets"]
                     > rules["antecedent_count"] * rules["consequent_count"])
    return eligible, eligible & positive_lift


def _filter_rules(rules, support_percent, confidence_percent):
    eligible, passed = _rule_masks(rules, support_percent, confidence_percent)
    selected = rules.loc[passed].sort_values(
        ["lift", "joint_count", "antecedent", "consequent"],
        ascending=[False, False, True, True],
    )
    return selected, int(eligible.sum())


def _score_rule(index, baskets, left, right):
    left_ids, right_ids = index.get(left, set()), index.get(right, set())
    return _metrics(baskets, len(left_ids), len(right_ids), len(left_ids & right_ids))


def _temporal_evaluation(clean, items, dates, end_day):
    # 末日及前 29 个自然日留出。跨边界的异常发票整单排除，避免同单泄漏。
    start = end_day - pd.Timedelta(days=29)
    train_ids = dates.index[dates["max"] < start]
    holdout_ids = dates.index[dates["min"] >= start]
    train_index = _invoice_sets(items.loc[items["InvoiceNo"].isin(train_ids)])
    holdout_index = _invoice_sets(items.loc[items["InvoiceNo"].isin(holdout_ids)])
    train_names = _product_names(clean.loc[clean["InvoiceNo"].isin(train_ids)])
    train_candidates = _apriori_pairs(train_index, len(train_ids), train_names)
    selected, _ = _filter_rules(train_candidates, MIN_SUPPORT_PERCENT, MIN_CONFIDENCE_PERCENT)
    compared = selected.rename(columns={col: "train_" + col for col in METRICS}).reset_index(drop=True)
    scores = [
        _score_rule(holdout_index, len(holdout_ids), left, right)
        for left, right in compared[["antecedent", "consequent"]].itertuples(index=False, name=None)
    ]
    test = pd.DataFrame(scores, columns=METRICS)
    _, passed = _rule_masks(test, MIN_SUPPORT_PERCENT, MIN_CONFIDENCE_PERCENT)
    compared = pd.concat([compared, test.add_prefix("holdout_")], axis=1)
    compared["holdout_pass"] = passed
    return compared, {
        "holdout_start": start.date().isoformat(), "holdout_end": end_day.date().isoformat(),
        "train_baskets": len(train_ids), "holdout_baskets": len(holdout_ids),
        "cross_boundary_baskets_excluded": len(dates) - len(train_ids) - len(holdout_ids),
        "train_rules": len(selected), "holdout_rules_passing": int(passed.sum()),
        "holdout_rules_with_antecedent": int((test["antecedent_count"] > 0).sum()),
    }


def analyze_baskets(clean: pd.DataFrame, out: Path) -> dict:
    """基于已清洗的正向商品明细生成四张 CSV 并返回可序列化的结果概要。

    输入含 InvoiceNo、StockCode、InvoiceDate、Description。发票和商品编码为文本，
    发票日期为非空 datetime。单品篮保留在全部概率的分母中。指标为比例。
    """
    if clean.empty or clean["InvoiceDate"].isna().any():
        raise ValueError("购物篮分析需要非空明细和有效的发票日期。")
    items = clean[["InvoiceNo", "StockCode"]].drop_duplicates()
    dates = clean.groupby("InvoiceNo")["InvoiceDate"].agg(["min", "max"])
    baskets = len(dates)
    names = _product_names(clean)
    index = _invoice_sets(items)
    candidates = _apriori_pairs(index, baskets, names)
    rules, _ = _filter_rules(candidates, MIN_SUPPORT_PERCENT, MIN_CONFIDENCE_PERCENT)
    sensitivity = []
    for support in (1, 2, 20):
        for confidence in (60, 90):
            selected, before_lift = _filter_rules(candidates, support, confidence)
            sensitivity.append({
                "min_support": support / 100, "min_confidence": confidence / 100,
                "min_joint_count": (baskets * support + 99) // 100,
                "rules_before_lift": before_lift, "rules_after_lift_gt_1": len(selected),
            })
    left, right = TEA_PAIR
    tea = {
        "antecedent": left, "antecedent_name": names.get(left, "GREEN REGENCY TEACUP AND SAUCER"),
        "consequent": right, "consequent_name": names.get(right, "ROSES REGENCY TEACUP AND SAUCER"),
        **_score_rule(index, baskets, left, right),
    }
    end_day = dates["max"].max().normalize()
    holdout_rules, holdout_summary = _temporal_evaluation(clean, items, dates, end_day)
    for filename, frame in [
        ("association_rules.csv", rules),
        ("association_sensitivity.csv", pd.DataFrame(sensitivity)),
        ("association_tea_example.csv", pd.DataFrame([tea])),
        ("association_holdout.csv", holdout_rules),
    ]:
        frame.to_csv(out / filename, index=False, encoding="utf-8-sig")
    return {
        "baskets": baskets, "multi_item_baskets": int((items.groupby("InvoiceNo").size() >= 2).sum()),
        "products": len(index), "rules": len(rules), "min_support": MIN_SUPPORT_PERCENT / 100,
        "min_confidence": MIN_CONFIDENCE_PERCENT / 100, "sensitivity": sensitivity,
        "tea_example": tea, **holdout_summary,
    }
