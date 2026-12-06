"""将已验证的共购规则和训练期客户分群联结成一次可复查的运营案例。"""
from pathlib import Path

import pandas as pd

from basket import TEA_PAIR


def evaluate_cross_sell(clean: pd.DataFrame, out: Path, baskets: dict):
    left, right = TEA_PAIR
    rules = pd.read_csv(out / "association_holdout.csv", dtype={"antecedent":"string","consequent":"string"})
    rule = rules.loc[rules.antecedent.eq(left) & rules.consequent.eq(right)]
    if len(rule) != 1:
        raise ValueError("示例茶杯规则未通过训练期筛选，无法用作本次联合案例。")
    cutoff = pd.Timestamp(baskets["holdout_start"])
    end = pd.Timestamp(baskets["holdout_end"]) + pd.Timedelta(days=1)
    known = clean.dropna(subset=["CustomerID"])
    history = known.loc[known.InvoiceDate.lt(cutoff)]
    future = known.loc[known.InvoiceDate.ge(cutoff) & known.InvoiceDate.lt(end)]
    def buyers(frame, code):
        return set(frame.loc[frame.StockCode.eq(code),"CustomerID"])
    # 客群和入选资格只取自截点以前，后30天的购买仅作观察。
    eligible = buyers(history,left) - buyers(history,right)
    customers = pd.read_csv(out / "cluster_customers.csv",dtype={"CustomerID":"string"})
    pool = customers.loc[customers.CustomerID.isin(eligible), ["CustomerID","cluster"]].copy()
    if len(pool) != len(eligible):
        raise ValueError("训练客户表与运营候选人无法一一匹配")
    pool["bought_consequent_next30d"] = pool.CustomerID.isin(buyers(future,right))
    groups = pool.groupby("cluster").agg(eligible=("CustomerID","size"), buyers_next30d=("bought_consequent_next30d","sum"))
    groups = groups.reindex(sorted(customers.cluster.unique()),fill_value=0).reset_index()
    groups["observed_rate"] = groups.buyers_next30d.div(groups.eligible.where(groups.eligible.gt(0)))
    groups.to_csv(out / "cross_sell_cohort.csv",index=False,encoding="utf-8-sig")
    return {"antecedent":left,"consequent":right,"eligible":len(pool),
            "buyers_next30d":int(pool.bought_consequent_next30d.sum()),
            "training_confidence":float(rule.train_confidence.iloc[0]),
            "holdout_confidence":float(rule.holdout_confidence.iloc[0])}
