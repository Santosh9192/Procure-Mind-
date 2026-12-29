"""Synthetic procurement dataset generation.

The generator produces one row per invoice with the raw values that a real
deployment would have after document extraction and PO matching. Labels are
kept in separate columns and are never used as model features.

Scenarios:
- normal
- duplicate_invoice          (fraud label)
- abnormal_amount            (fraud label)
- po_mismatch                (anomaly only)
- unusual_vendor_behavior    (fraud label)
- repeated_payment           (fraud label)
- sudden_price_increase      (anomaly only)
- profile_change             (anomaly only)
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import pandas as pd

from ml.config import (
    DATASET_MONTHS,
    DATASET_START,
    FRAUD_SCENARIOS,
    SCENARIO_WEIGHTS,
    SEED,
    VENDOR_COUNT,
)

SCENARIO_NAMES = list(SCENARIO_WEIGHTS)
SCENARIO_PROBABILITIES = np.array([SCENARIO_WEIGHTS[name] for name in SCENARIO_NAMES], dtype=float)
SCENARIO_PROBABILITIES = SCENARIO_PROBABILITIES / SCENARIO_PROBABILITIES.sum()

ITEM_NAMES = [
    "Industrial Bearings",
    "Steel Fasteners Kit",
    "Hydraulic Pump Service",
    "Copper Tubing",
    "Sealing Rings",
    "Safety Gloves",
    "Air Filters",
    "Conveyor Belt",
    "Welding Rods",
    "Gearbox Oil",
]
VENDOR_PREFIXES = ["Acme", "Zeta", "Northwind", "Vertex", "Orion", "Delta", "Summit", "Blue Ridge", "Ironwood", "Crestline"]
VENDOR_SUFFIXES = ["Industrial Supplies", "Trading", "Components", "Logistics", "Manufacturing", "Parts"]


@dataclass(frozen=True)
class SyntheticDataset:
    """Dataset rows plus a short description of how they were made."""

    frame: pd.DataFrame
    seed: int
    description: dict[str, object]

    @property
    def scenario_counts(self) -> dict[str, int]:
        return {str(key): int(value) for key, value in self.frame["scenario"].value_counts().sort_index().items()}


def _make_vendors(rng: np.random.Generator) -> list[dict]:
    vendors = []
    for index in range(VENDOR_COUNT):
        name = f"{VENDOR_PREFIXES[index % len(VENDOR_PREFIXES)]} {VENDOR_SUFFIXES[(index * 7) % len(VENDOR_SUFFIXES)]}"
        mean_amount = float(np.exp(rng.uniform(np.log(600), np.log(30000))))
        cadence = int(rng.integers(4, 22))
        catalog = []
        for line in range(int(rng.integers(2, 5))):
            quantity = float(rng.integers(5, 120))
            unit_price = round(mean_amount / quantity * rng.uniform(0.8, 1.2), 2)
            catalog.append(
                {
                    "po_number": f"PO-{index + 1:03d}-{line + 1}",
                    "po_quantity": quantity,
                    "po_unit_price": unit_price,
                    "po_amount": round(quantity * unit_price, 2),
                    "item": ITEM_NAMES[(index + line) % len(ITEM_NAMES)],
                }
            )
        vendors.append(
            {
                "vendor_id": f"V{index + 1:03d}",
                "vendor_name": name,
                "mean_amount": mean_amount,
                "cadence": cadence,
                "catalog": catalog,
                "tenure_start": date.fromisoformat(DATASET_START) - timedelta(days=int(rng.integers(60, 1200))),
            }
        )
    return vendors


def generate_synthetic_dataset(*, seed: int = SEED, months: int = DATASET_MONTHS, vendor_count: int = VENDOR_COUNT) -> SyntheticDataset:
    """Build a reproducible synthetic invoice dataset with labelled scenarios."""
    rng = np.random.default_rng(seed)
    vendor_count = max(1, vendor_count)
    # _make_vendors uses VENDOR_COUNT; trim or repeat deterministically for other sizes.
    vendors = _make_vendors(rng)[:vendor_count]
    start = date.fromisoformat(DATASET_START)
    end = start + timedelta(days=int(months * 30.5))

    rows: list[dict] = []
    counter = 0

    def next_id() -> str:
        nonlocal counter
        counter += 1
        return f"T{counter:06d}"

    def add_row(
        vendor: dict,
        when: date,
        *,
        scenario: str,
        amount: float,
        invoice_number: str,
        catalog_entry: dict | None,
        quantity: float | None,
        unit_price: float | None,
        duplicate_number: int = 0,
        duplicate_document: int = 0,
        profile_change_days: int | None = None,
    ) -> None:
        rows.append(
            {
                "transaction_id": next_id(),
                "vendor_id": vendor["vendor_id"],
                "vendor_name": vendor["vendor_name"],
                "invoice_date": pd.Timestamp(when),
                "invoice_number": invoice_number,
                "amount": round(float(amount), 2),
                "po_number": catalog_entry["po_number"] if catalog_entry else None,
                "po_amount": float(catalog_entry["po_amount"]) if catalog_entry else np.nan,
                "invoice_quantity": float(quantity) if quantity is not None else np.nan,
                "po_quantity": float(catalog_entry["po_quantity"]) if catalog_entry else np.nan,
                "unit_price": round(float(unit_price), 4) if unit_price is not None else np.nan,
                "po_unit_price": float(catalog_entry["po_unit_price"]) if catalog_entry else np.nan,
                "duplicate_number_flag": int(duplicate_number),
                "duplicate_document_flag": int(duplicate_document),
                "profile_change_flag": int(profile_change_days is not None),
                "profile_change_days_ago": int(profile_change_days) if profile_change_days is not None else np.nan,
                "vendor_tenure_days": int((when - vendor["tenure_start"]).days),
                "scenario": scenario,
                "is_fraud": int(scenario in FRAUD_SCENARIOS),
                "is_anomaly": int(scenario != "normal"),
            }
        )

    for vendor in vendors:
        current = start + timedelta(days=int(rng.integers(0, 12)))
        sequence = 0
        last_invoice: dict | None = None
        while current < end:
            scenario = str(rng.choice(SCENARIO_NAMES, p=SCENARIO_PROBABILITIES))
            catalog_entry = vendor["catalog"][int(rng.integers(0, len(vendor["catalog"])))]
            mean_amount = vendor["mean_amount"]

            if scenario == "normal":
                use_po = rng.random() > 0.06
                entry = catalog_entry if use_po else None
                quantity = entry["po_quantity"] if entry else float(rng.integers(5, 120))
                unit_price = entry["po_unit_price"] if entry else round(mean_amount / quantity, 2)
                noise = 1 + rng.normal(0, 0.03)
                amount = entry["po_amount"] * noise if entry else quantity * unit_price * noise
                sequence += 1
                add_row(
                    vendor,
                    current,
                    scenario=scenario,
                    amount=amount,
                    invoice_number=f"{vendor['vendor_id']}-{sequence:05d}",
                    catalog_entry=entry,
                    quantity=quantity,
                    unit_price=unit_price,
                    duplicate_document=int(rng.random() < 0.005),
                )

            elif scenario == "duplicate_invoice":
                if last_invoice is not None:
                    amount = last_invoice["amount"]
                    number = last_invoice["invoice_number"]
                    duplicate_document = int(rng.random() < 0.5)
                else:
                    amount = mean_amount * (1 + rng.normal(0, 0.05))
                    number = f"DUP-{vendor['vendor_id']}-{int(rng.integers(1000, 9999))}"
                    duplicate_document = 1
                sequence += 1
                add_row(
                    vendor,
                    current,
                    scenario=scenario,
                    amount=amount,
                    invoice_number=number,
                    catalog_entry=catalog_entry,
                    quantity=catalog_entry["po_quantity"],
                    unit_price=catalog_entry["po_unit_price"],
                    duplicate_number=1,
                    duplicate_document=duplicate_document,
                )

            elif scenario == "abnormal_amount":
                sequence += 1
                amount = mean_amount * float(rng.uniform(3.0, 8.0))
                quantity = float(rng.integers(5, 60))
                add_row(
                    vendor,
                    current,
                    scenario=scenario,
                    amount=round(amount, -2),  # round-number invoices are a common red flag
                    invoice_number=f"{vendor['vendor_id']}-{sequence:05d}",
                    catalog_entry=None,
                    quantity=quantity,
                    unit_price=round(amount / quantity, 2),
                )

            elif scenario == "po_mismatch":
                sequence += 1
                quantity = catalog_entry["po_quantity"] * (1 + float(rng.uniform(0.15, 0.6)))
                unit_price = catalog_entry["po_unit_price"] * (1 + float(rng.uniform(0, 0.15)))
                add_row(
                    vendor,
                    current,
                    scenario=scenario,
                    amount=quantity * unit_price,
                    invoice_number=f"{vendor['vendor_id']}-{sequence:05d}",
                    catalog_entry=catalog_entry,
                    quantity=quantity,
                    unit_price=unit_price,
                )

            elif scenario == "sudden_price_increase":
                sequence += 1
                quantity = catalog_entry["po_quantity"]
                unit_price = catalog_entry["po_unit_price"] * (1 + float(rng.uniform(0.25, 0.6)))
                add_row(
                    vendor,
                    current,
                    scenario=scenario,
                    amount=quantity * unit_price,
                    invoice_number=f"{vendor['vendor_id']}-{sequence:05d}",
                    catalog_entry=catalog_entry,
                    quantity=quantity,
                    unit_price=unit_price,
                )

            elif scenario == "unusual_vendor_behavior":
                burst_size = int(rng.integers(5, 8))
                for offset in range(burst_size):
                    sequence += 1
                    quantity = float(rng.integers(5, 40))
                    unit_price = round(mean_amount * float(rng.uniform(1.5, 3.0)) / quantity, 2)
                    add_row(
                        vendor,
                        current + timedelta(days=offset // 3),
                        scenario=scenario,
                        amount=quantity * unit_price,
                        invoice_number=f"{vendor['vendor_id']}-{sequence:05d}",
                        catalog_entry=None,
                        quantity=quantity,
                        unit_price=unit_price,
                    )

            elif scenario == "repeated_payment":
                repeat_amount = catalog_entry["po_amount"] * float(rng.uniform(0.9, 1.1))
                for offset in (0, 1, int(rng.integers(3, 6))):
                    sequence += 1
                    add_row(
                        vendor,
                        current + timedelta(days=offset),
                        scenario=scenario,
                        amount=repeat_amount,
                        invoice_number=f"{vendor['vendor_id']}-{sequence:05d}",
                        catalog_entry=catalog_entry,
                        quantity=catalog_entry["po_quantity"],
                        unit_price=catalog_entry["po_unit_price"],
                    )

            elif scenario == "profile_change":
                sequence += 1
                entry = catalog_entry
                add_row(
                    vendor,
                    current,
                    scenario=scenario,
                    amount=entry["po_amount"] * (1 + rng.normal(0, 0.03)),
                    invoice_number=f"{vendor['vendor_id']}-{sequence:05d}",
                    catalog_entry=entry,
                    quantity=entry["po_quantity"],
                    unit_price=entry["po_unit_price"],
                    profile_change_days=int(rng.integers(1, 25)),
                )

            last_invoice = rows[-1]
            current += timedelta(days=max(1, int(rng.normal(vendor["cadence"], 2.5))))

    frame = pd.DataFrame(rows).sort_values(["invoice_date", "vendor_id", "transaction_id"]).reset_index(drop=True)
    frame["invoice_number"] = frame["invoice_number"].astype(str)
    description = {
        "seed": seed,
        "months": months,
        "vendor_count": len(vendors),
        "rows": int(len(frame)),
        "fraud_rate": round(float(frame["is_fraud"].mean()), 6),
        "anomaly_rate": round(float(frame["is_anomaly"].mean()), 6),
        "scenario_counts": {str(k): int(v) for k, v in frame["scenario"].value_counts().sort_index().items()},
        "generated_by": "ml.synthetic.generate_synthetic_dataset",
    }
    return SyntheticDataset(frame=frame, seed=seed, description=description)
