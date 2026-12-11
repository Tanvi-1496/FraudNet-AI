"""Validation and cleaning for transaction tables (generated or uploaded as CSV).

The cleaning rules are explicit and reported back to the user, rather than rows being
silently dropped:

* required columns must exist (case-insensitive, surrounding whitespace ignored),
* timestamps must parse; amounts must be positive finite numbers,
* ``tx_type`` must be one of the supported types and have the counterparties it needs,
* exact duplicate ``transaction_id`` values are removed (first occurrence kept),
* optional columns (device, IP, channel, currency) are filled with ``None`` / defaults.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

TX_TYPES = ("transfer", "payment", "deposit", "withdrawal")
REQUIRED_COLUMNS = ("timestamp", "tx_type", "amount")
OPTIONAL_COLUMNS = (
    "transaction_id",
    "src_account",
    "dst_account",
    "merchant_id",
    "device_id",
    "ip_address",
    "channel",
    "currency",
)
ID_PATTERN = r"^[A-Za-z0-9_.:\-]{1,64}$"
MAX_AMOUNT = 10_000_000.0


@dataclass
class ValidationReport:
    rows_received: int = 0
    rows_valid: int = 0
    duplicates_removed: int = 0
    rejected: list[dict] = field(default_factory=list)
    missing_values_filled: dict[str, int] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def to_dict(self) -> dict:
        return {
            "rows_received": self.rows_received,
            "rows_valid": self.rows_valid,
            "rows_rejected": len(self.rejected),
            "duplicates_removed": self.duplicates_removed,
            "missing_values_filled": self.missing_values_filled,
            "rejected_examples": self.rejected[:25],
            "errors": self.errors,
        }


def _reject(report: ValidationReport, mask: pd.Series, df: pd.DataFrame, reason: str) -> pd.Series:
    for idx in df.index[mask][:50]:
        report.rejected.append({"row": int(idx) + 2, "reason": reason})  # +2: header + 1-based
    if mask.sum() > 50:
        report.rejected.extend({"row": None, "reason": reason} for _ in range(int(mask.sum()) - 50))
    return ~mask


def validate_transactions(raw: pd.DataFrame) -> tuple[pd.DataFrame, ValidationReport]:
    """Return (clean_df, report). ``clean_df`` only contains rows that passed every rule."""
    report = ValidationReport(rows_received=len(raw))
    df = raw.copy()
    df.columns = [str(c).strip().lower() for c in df.columns]
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        report.errors.append(f"Missing required column(s): {', '.join(missing)}")
        return df.iloc[0:0], report
    for col in OPTIONAL_COLUMNS:
        if col not in df.columns:
            df[col] = None
    df = df[list(REQUIRED_COLUMNS) + list(OPTIONAL_COLUMNS)]

    # normalise strings; empty strings become missing
    for col in ("tx_type", *OPTIONAL_COLUMNS):
        df[col] = df[col].astype("string").str.strip()
        df.loc[df[col] == "", col] = pd.NA
    df["tx_type"] = df["tx_type"].str.lower()

    keep = pd.Series(True, index=df.index)
    df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce", utc=True, format="mixed").dt.tz_localize(None)
    keep &= _reject(report, df["timestamp"].isna() & keep, df, "unparseable timestamp")

    df["amount"] = pd.to_numeric(df["amount"], errors="coerce")
    bad_amount = ~np.isfinite(df["amount"].astype(float)) | (df["amount"] <= 0) | (df["amount"] > MAX_AMOUNT)
    keep &= _reject(report, bad_amount.fillna(True) & keep, df, f"amount must be > 0 and <= {MAX_AMOUNT:,.0f}")

    keep &= _reject(report, ~df["tx_type"].isin(TX_TYPES).fillna(False) & keep, df, f"tx_type must be one of {', '.join(TX_TYPES)}")

    needs = {
        "transfer": ("src_account", "dst_account"),
        "payment": ("src_account", "merchant_id"),
        "deposit": ("dst_account",),
        "withdrawal": ("src_account",),
    }
    for tx_type, cols in needs.items():
        m = (df["tx_type"] == tx_type).fillna(False)
        for col in cols:
            keep &= _reject(report, m & df[col].isna() & keep, df, f"{tx_type} requires {col}")

    for col in ("transaction_id", "src_account", "dst_account", "merchant_id", "device_id"):
        bad = df[col].notna() & ~df[col].fillna("").str.match(ID_PATTERN).fillna(False)
        keep &= _reject(report, bad & keep, df, f"{col} contains invalid characters")
    bad_ip = df["ip_address"].notna() & ~df["ip_address"].fillna("").str.match(r"^[0-9a-fA-F:.]{3,45}$").fillna(False)
    keep &= _reject(report, bad_ip & keep, df, "ip_address is not a valid IP")
    keep &= _reject(report, (df["src_account"] == df["dst_account"]).fillna(False) & keep, df, "src_account equals dst_account")

    df = df[keep].copy()
    if df["transaction_id"].notna().any():
        before = len(df)
        has_id = df["transaction_id"].notna()
        df = pd.concat([df[has_id].drop_duplicates("transaction_id", keep="first"), df[~has_id]]).sort_index()
        report.duplicates_removed = before - len(df)

    for col, default in (("channel", "online"), ("currency", "USD")):
        n = int(df[col].isna().sum())
        if n:
            report.missing_values_filled[col] = n
            df[col] = df[col].fillna(default)
    for col in ("device_id", "ip_address"):
        n = int(df[col].isna().sum())
        if n:
            report.missing_values_filled[f"{col} (left empty: no graph edge created)"] = n

    df["amount"] = df["amount"].astype(float).round(2)
    df = df.sort_values("timestamp", kind="stable").reset_index(drop=True)
    report.rows_valid = len(df)
    return df, report


def dataset_quality(tx: pd.DataFrame) -> dict:
    """Column-level quality profile for the dataset-quality report."""
    out = {"rows": int(len(tx)), "columns": []}
    for col in tx.columns:
        s = tx[col]
        out["columns"].append(
            {
                "name": col,
                "dtype": str(s.dtype),
                "missing": int(s.isna().sum()),
                "missing_pct": round(float(s.isna().mean() * 100), 2) if len(s) else 0.0,
                "unique": int(s.nunique(dropna=True)),
            }
        )
    if "transaction_id" in tx:
        out["duplicate_ids"] = int(tx["transaction_id"].duplicated().sum())
    return out
