"""Feature engineering for procurement transactions.

Every history feature uses only the vendor's *earlier* invoices (past-only
windows), so a row cannot learn from its own label or from future records.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ml.config import FEATURE_COLUMNS

_ONE_DAY = np.timedelta64(1, "D")


def _safe_ratio(numerator: float, denominator: float) -> float:
    if denominator is None or not np.isfinite(denominator) or denominator == 0:
        return float("nan")
    return float(numerator) / float(denominator)


def compute_features(frame: pd.DataFrame) -> pd.DataFrame:
    """Return one feature row per input transaction.

    Required raw columns: vendor_id, invoice_date, invoice_number, amount,
    po_amount, invoice_quantity, po_quantity, unit_price, po_unit_price,
    duplicate_number_flag, duplicate_document_flag, profile_change_flag,
    profile_change_days_ago, vendor_tenure_days.
    """
    work = frame.sort_values(["vendor_id", "invoice_date", "transaction_id"]).reset_index(drop=True)
    rows: list[dict[str, float]] = []

    for _, group in work.groupby("vendor_id", sort=False):
        amounts = group["amount"].to_numpy(dtype=float)
        dates = group["invoice_date"].to_numpy(dtype="datetime64[ns]")
        po_amounts = group["po_amount"].to_numpy(dtype=float)
        quantities = group["invoice_quantity"].to_numpy(dtype=float)
        po_quantities = group["po_quantity"].to_numpy(dtype=float)
        unit_prices = group["unit_price"].to_numpy(dtype=float)
        po_unit_prices = group["po_unit_price"].to_numpy(dtype=float)

        for index in range(len(group)):
            current_date = dates[index]
            prior_amounts = amounts[:index]
            prior_dates = dates[:index]
            age_days = (current_date - prior_dates) / _ONE_DAY if index else np.array([])
            window_7d = age_days <= 7 if index else np.array([], dtype=bool)
            window_30d = age_days <= 30 if index else np.array([], dtype=bool)

            mean_prior = float(np.mean(prior_amounts)) if index else float("nan")
            median_prior = float(np.median(prior_amounts)) if index else float("nan")
            std_prior = float(np.std(prior_amounts, ddof=1)) if index > 1 else float("nan")
            max_prior = float(np.max(prior_amounts)) if index else float("nan")

            po_amount = po_amounts[index]
            invoice_quantity = quantities[index]
            po_quantity = po_quantities[index]
            unit_price = unit_prices[index]
            po_unit_price = po_unit_prices[index]
            has_po = int(np.isfinite(po_amount))

            values = {
                "amount": float(amounts[index]),
                "log_amount": float(np.log1p(max(amounts[index], 0.0))),
                "amount_vs_vendor_mean_ratio": _safe_ratio(amounts[index], mean_prior),
                "amount_vs_vendor_median_ratio": _safe_ratio(amounts[index], median_prior),
                "amount_zscore_vendor": _safe_ratio(amounts[index] - mean_prior, std_prior),
                "amount_vs_vendor_max_ratio": _safe_ratio(amounts[index], max_prior),
                "amount_vs_previous_invoice_ratio": _safe_ratio(amounts[index], prior_amounts[-1]) if index else float("nan"),
                "vendor_prior_invoice_count": float(index),
                "vendor_transaction_count_30d": float(window_30d.sum()),
                "vendor_amount_30d": float(np.sum(prior_amounts[window_30d])) if index else 0.0,
                "vendor_amount_7d": float(np.sum(prior_amounts[window_7d])) if index else 0.0,
                "days_since_previous_invoice": float(age_days[-1]) if index else float("nan"),
                "same_day_invoice_count": float(np.sum(prior_dates == current_date)) if index else 0.0,
                "identical_amount_count_30d": float(
                    np.sum(window_30d & (np.abs(prior_amounts - amounts[index]) <= 0.01))
                )
                if index
                else 0.0,
                "payment_count_7d": float(window_7d.sum()),
                "payment_count_30d": float(window_30d.sum()),
                "has_po": float(has_po),
                "invoice_po_amount_ratio": _safe_ratio(amounts[index], po_amount) if has_po else float("nan"),
                "po_amount_difference_pct": _safe_ratio(amounts[index] - po_amount, po_amount) * 100
                if has_po
                else float("nan"),
                "po_quantity_variance_pct": _safe_ratio(invoice_quantity - po_quantity, po_quantity) * 100
                if has_po
                else float("nan"),
                "po_unit_price_variance_pct": _safe_ratio(unit_price - po_unit_price, po_unit_price) * 100
                if has_po
                else float("nan"),
                "duplicate_number_flag": float(group["duplicate_number_flag"].iloc[index]),
                "duplicate_document_flag": float(group["duplicate_document_flag"].iloc[index]),
                "vendor_profile_change_flag": float(group["profile_change_flag"].iloc[index]),
                "vendor_profile_change_days_ago": float(group["profile_change_days_ago"].iloc[index])
                if np.isfinite(group["profile_change_days_ago"].iloc[index])
                else -1.0,
                "round_amount_flag": float(amounts[index] >= 100 and amounts[index] % 100 == 0),
                "vendor_tenure_days": float(group["vendor_tenure_days"].iloc[index]),
            }
            rows.append(values)

    features = pd.DataFrame(rows, columns=FEATURE_COLUMNS)
    features = features.replace([np.inf, -np.inf], np.nan)
    meta_columns = [
        column
        for column in ("transaction_id", "vendor_id", "invoice_date", "scenario", "is_fraud", "is_anomaly")
        if column in work.columns
    ]
    return pd.concat([work[meta_columns], features], axis=1)


def feature_frame(features: pd.DataFrame) -> pd.DataFrame:
    """Select the model feature contract in its fixed column order."""
    return features[FEATURE_COLUMNS].astype(float)


def features_from_snapshot(values: dict[str, float | None]) -> dict[str, float]:
    """Build one feature row from a transaction plus pre-computed vendor history.

    This is the inference counterpart of :func:`compute_features` and uses the
    same feature definitions, but it takes the history numbers as input instead
    of scanning a vendor's earlier rows.
    """

    def number(key: str) -> float | None:
        raw = values.get(key)
        if raw is None:
            return None
        try:
            value = float(raw)
        except (TypeError, ValueError):
            return None
        return value if np.isfinite(value) else None

    amount = number("amount") or 0.0
    po_amount = number("po_amount")
    invoice_quantity = number("invoice_quantity")
    po_quantity = number("po_quantity")
    unit_price = number("unit_price")
    po_unit_price = number("po_unit_price")
    mean_prior = number("vendor_mean_amount")
    median_prior = number("vendor_median_amount")
    std_prior = number("vendor_std_amount")
    max_prior = number("vendor_max_amount")
    previous_amount = number("previous_invoice_amount")
    has_po = po_amount is not None

    row = {
        "amount": amount,
        "log_amount": float(np.log1p(max(amount, 0.0))),
        "amount_vs_vendor_mean_ratio": _safe_ratio(amount, mean_prior or float("nan")),
        "amount_vs_vendor_median_ratio": _safe_ratio(amount, median_prior or float("nan")),
        "amount_zscore_vendor": _safe_ratio(amount - mean_prior, std_prior) if mean_prior is not None else float("nan"),
        "amount_vs_vendor_max_ratio": _safe_ratio(amount, max_prior or float("nan")),
        "amount_vs_previous_invoice_ratio": _safe_ratio(amount, previous_amount or float("nan")),
        "vendor_prior_invoice_count": float(number("vendor_prior_invoice_count") or 0),
        "vendor_transaction_count_30d": float(number("vendor_transaction_count_30d") or 0),
        "vendor_amount_30d": float(number("vendor_amount_30d") or 0),
        "vendor_amount_7d": float(number("vendor_amount_7d") or 0),
        "days_since_previous_invoice": float(number("days_since_previous_invoice"))
        if number("days_since_previous_invoice") is not None
        else float("nan"),
        "same_day_invoice_count": float(number("same_day_invoice_count") or 0),
        "identical_amount_count_30d": float(number("identical_amount_count_30d") or 0),
        "payment_count_7d": float(number("payment_count_7d") or 0),
        "payment_count_30d": float(number("payment_count_30d") or 0),
        "has_po": float(has_po),
        "invoice_po_amount_ratio": _safe_ratio(amount, po_amount) if has_po else float("nan"),
        "po_amount_difference_pct": _safe_ratio(amount - po_amount, po_amount) * 100 if has_po else float("nan"),
        "po_quantity_variance_pct": _safe_ratio(invoice_quantity - po_quantity, po_quantity) * 100
        if has_po and invoice_quantity is not None and po_quantity is not None
        else float("nan"),
        "po_unit_price_variance_pct": _safe_ratio(unit_price - po_unit_price, po_unit_price) * 100
        if has_po and unit_price is not None and po_unit_price is not None
        else float("nan"),
        "duplicate_number_flag": float(number("duplicate_number_flag") or 0),
        "duplicate_document_flag": float(number("duplicate_document_flag") or 0),
        "vendor_profile_change_flag": float(number("vendor_profile_change_flag") or 0),
        "vendor_profile_change_days_ago": float(number("vendor_profile_change_days_ago"))
        if number("vendor_profile_change_days_ago") is not None
        else -1.0,
        "round_amount_flag": float(amount >= 100 and amount % 100 == 0),
        "vendor_tenure_days": float(number("vendor_tenure_days") or 0),
    }
    return single_feature_row(row)


def single_feature_row(values: dict[str, float]) -> dict[str, float]:
    """Build a feature dict for one transaction; missing values are NaN (imputed later)."""
    row: dict[str, float] = {}
    for column in FEATURE_COLUMNS:
        raw = values.get(column)
        try:
            row[column] = float(raw) if raw is not None else float("nan")
        except (TypeError, ValueError):
            row[column] = float("nan")
    return row
