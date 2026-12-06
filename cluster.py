"""Retail customer RFM clustering and validation on subsequent purchases."""

from pathlib import Path
from statistics import NormalDist

import numpy as np
import pandas as pd
from scipy.stats import chi2_contingency
from sklearn import config_context
from sklearn.cluster import KMeans
from sklearn.metrics import adjusted_rand_score, silhouette_score
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits


FEATURES = ["recency_days", "frequency", "monetary_gbp"]
CUTOFF = pd.Timestamp("2011-11-10")
END_EXCLUSIVE = pd.Timestamp("2011-12-10")
SEED = 42


def _rfm(sales, reference):
    customers = sales.groupby("CustomerID", sort=True).agg(
        last_purchase=("InvoiceDate", "max"),
        frequency=("InvoiceNo", "nunique"),
        monetary_gbp=("amount", "sum"),
    )
    customers["recency_days"] = (reference - customers["last_purchase"].dt.normalize()).dt.days
    return customers[FEATURES].copy()


def _repurchase_table(customers):
    table = (
        customers.groupby("cluster")["repurchased"]
        .agg(customers="size", repurchasers="sum")
        .reset_index()
    )
    n = table["customers"]
    p = table["repurchasers"] / n
    z = NormalDist().inv_cdf(0.975)
    denominator = 1 + z**2 / n
    center = (p + z**2 / (2 * n)) / denominator
    radius = z * np.sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / denominator
    table["repurchase_rate"] = p
    table["ci_low"] = (center - radius).clip(0, 1)
    table["ci_high"] = (center + radius).clip(0, 1)
    return table


def analyze_customers(clean: pd.DataFrame, out: Path) -> dict:
    """Fit on identified pre-Nov-10 customers and assess their next 30 days.

    Input is the common cleaned positive merchandise-sales table. Monetary
    value is gross merchandise spend in GBP before refunds. A repurchase is
    any recorded positive merchandise sale from the same ID in the holdout.
    """
    known = clean.loc[
        clean["CustomerID"].notna() & (clean["InvoiceDate"] < END_EXCLUSIVE),
        ["CustomerID", "InvoiceNo", "InvoiceDate", "Quantity", "UnitPrice"],
    ].copy()
    known["amount"] = known["Quantity"] * known["UnitPrice"]
    history = known.loc[known["InvoiceDate"] < CUTOFF]
    customers = _rfm(history, CUTOFF)
    if len(customers) < 3:
        raise ValueError("At least three historical customers are required for silhouette analysis.")

    # R, F and M have different units and right tails. Treat all three equally
    # in Euclidean distance after fitting both transformations to history only.
    scaler = StandardScaler()
    transformed = scaler.fit_transform(np.log1p(customers[FEATURES]))
    max_k = min(6, len(customers) - 1, len(np.unique(transformed, axis=0)))
    if max_k < 2:
        raise ValueError("At least three historical customers and two distinct RFM vectors are required.")

    comparisons = []
    chosen = None
    best_score = -np.inf
    # Single-thread BLAS avoids overhead on small three-column matrices and
    # bounds memory use for the exact (all-customer) silhouette comparison.
    with threadpool_limits(limits=1), config_context(working_memory=96):
        for k in range(2, max_k + 1):
            model = KMeans(
                n_clusters=k, init="k-means++", n_init=20,
                max_iter=300, tol=1e-4, random_state=SEED, algorithm="lloyd",
            ).fit(transformed)
            score = float(silhouette_score(transformed, model.labels_))
            comparisons.append({
                "k": k,
                "silhouette": score,
                "inertia": float(model.inertia_),
                "smallest_cluster_n": int(np.bincount(model.labels_).min()),
            })
            # Ascending traversal resolves exact ties in favor of the smaller k.
            if score > best_score:
                best_score = score
                chosen = model

    selected_k = chosen.n_clusters
    comparison_table = pd.DataFrame(comparisons)
    comparison_table["selected"] = comparison_table["k"].eq(selected_k)
    centers = pd.DataFrame(
        np.expm1(scaler.inverse_transform(chosen.cluster_centers_)), columns=FEATURES
    )
    # Raw-unit centers are inverse-transformed log means, which are distinct
    # from within-cluster arithmetic means reported alongside them.
    centers = centers.sort_values(["monetary_gbp", "frequency", "recency_days"])
    centers["cluster"] = np.arange(1, selected_k + 1)
    customers["cluster"] = pd.Series(chosen.labels_, index=customers.index).map(centers["cluster"])
    customers["distance_to_center"] = np.linalg.norm(
        transformed - chosen.cluster_centers_[chosen.labels_], axis=1
    )
    grouped = customers.groupby("cluster", sort=True)
    profile = grouped.size().to_frame("customers")
    profile["share"] = profile["customers"] / len(customers)
    profile = profile.join(centers.set_index("cluster").add_suffix("_center"))
    profile = profile.join(grouped[FEATURES].mean().add_suffix("_mean"))
    profile = profile.join(grouped[FEATURES].median().add_suffix("_median")).reset_index()
    quantiles = customers.melt(
        id_vars="cluster", value_vars=FEATURES, var_name="metric", value_name="value"
    ).groupby(["cluster", "metric"])["value"].quantile([0.1, 0.25, 0.5, 0.75, 0.9]).unstack()
    quantiles.columns = ["p10", "p25", "p50", "p75", "p90"]

    holdout = known.loc[known["InvoiceDate"] >= CUTOFF]
    holdout_ids = pd.Index(holdout["CustomerID"].unique())
    customers["repurchased"] = customers.index.isin(holdout_ids)
    validation = _repurchase_table(customers)
    cells = np.column_stack((validation["repurchasers"], validation["customers"] - validation["repurchasers"]))
    chi_square = None
    if (cells.sum(axis=0) > 0).all():
        statistic, pvalue, df, expected = chi2_contingency(cells, correction=False)
        chi_square = {
            "statistic": float(statistic), "df": int(df), "p_value": float(pvalue),
            "cramers_v": float(np.sqrt(statistic / len(customers))),
            "min_expected": float(expected.min()),
        }

    # For a sensitivity check, cap the three original features at their
    # historical 99th percentiles and fit a separate model at the chosen k.
    clipped = customers[FEATURES].clip(upper=customers[FEATURES].quantile(0.99), axis="columns")
    clipped_x = StandardScaler().fit_transform(np.log1p(clipped))
    with threadpool_limits(limits=1):
        alternative = KMeans(**chosen.get_params()).fit_predict(clipped_x)
    tail_ari = float(adjusted_rand_score(chosen.labels_, alternative))

    # Operational snapshot after the validation window, with frozen model and
    # frozen scaling. Includes customers first observed in that window.
    current = _rfm(known, END_EXCLUSIVE)
    current_x = scaler.transform(np.log1p(current[FEATURES]))
    current["cluster"] = pd.Series(chosen.predict(current_x), index=current.index).map(centers["cluster"])
    current["new_since_cutoff"] = ~current.index.isin(customers.index)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    for name, frame in {
        "cluster_k": comparison_table,
        "cluster_profiles": profile,
        "cluster_customers": customers.reset_index(),
        "cluster_distribution": quantiles.reset_index(),
        "cluster_holdout": validation,
        "cluster_current_customers": current.reset_index(),
    }.items():
        frame.to_csv(out / f"{name}.csv", index=False, encoding="utf-8-sig")

    # Pick an easily audited two-invoice customer when available. Give the
    # constituent order totals, so R, F and M can each be checked by hand.
    two_visits = customers.index[customers["frequency"] == 2]
    example_id = two_visits[0] if len(two_visits) else customers.index[0]
    example_sales = history.loc[history["CustomerID"] == example_id]
    invoices = example_sales.groupby("InvoiceNo").agg(date=("InvoiceDate", "max"), gbp=("amount", "sum"))
    invoices["date"] = invoices["date"].dt.strftime("%Y-%m-%d")
    example = customers.loc[example_id]
    return {
        "train_start": history["InvoiceDate"].min().date().isoformat(),
        "history_end": (CUTOFF - pd.Timedelta(days=1)).date().isoformat(),
        "recency_reference": CUTOFF.date().isoformat(),
        "holdout_start": CUTOFF.date().isoformat(),
        "holdout_end": (END_EXCLUSIVE - pd.Timedelta(days=1)).date().isoformat(),
        "n_training_lines": len(history),
        "n_training_invoices": int(history["InvoiceNo"].nunique()),
        "n_customers": len(customers),
        "n_holdout_identified_customers": len(holdout_ids),
        "n_holdout_new_customers": len(holdout_ids.difference(customers.index)),
        "n_repurchasers": int(customers["repurchased"].sum()),
        "holdout_rate": float(customers["repurchased"].mean()),
        "chi_square": chi_square,
        "winsorized_99_ari": tail_ari,
        "current_customers": len(current),
        "current_new_customers": int(current["new_since_cutoff"].sum()),
        "current_reference": END_EXCLUSIVE.date().isoformat(),
        "selected_k": int(selected_k),
        "silhouette": best_score,
        "k_candidates": comparison_table.to_dict("records"),
        "profiles": profile.to_dict("records"),
        "validation": validation.to_dict("records"),
        "manual_check": {
            "CustomerID": str(example_id), "recency_days": int(example["recency_days"]),
            "frequency": int(example["frequency"]), "monetary_gbp": float(example["monetary_gbp"]),
            "invoices": invoices.reset_index().to_dict("records"),
        },
    }
