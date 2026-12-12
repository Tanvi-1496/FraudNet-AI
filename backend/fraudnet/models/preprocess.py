"""Feature pre-processing shared by all models.

Count-like features are heavy-tailed, so they are ``log1p``-transformed before
standardisation. The scaler is fitted on the **training snapshot only** and reused
unchanged for validation, test and production scoring.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.preprocessing import StandardScaler

LOG_FEATURES = {
    "account_age_days",
    "n_transfers_out",
    "n_transfers_in",
    "n_payments",
    "n_deposits",
    "n_withdrawals",
    "n_out_counterparties",
    "n_in_counterparties",
    "small_cash_deposits",
    "n_devices",
    "n_ips",
    "tx_per_active_day",
    "max_accounts_per_device",
    "max_accounts_per_ip",
    "device_shared_neighbours",
    "ip_shared_neighbours",
    "transfer_pagerank",
    "transfer_degree",
    "reciprocal_counterparties",
    "passthrough_ratio",
}


class FeaturePreprocessor:
    def __init__(self, columns: list[str]):
        self.columns = list(columns)
        self.scaler = StandardScaler()

    def _transform_raw(self, df: pd.DataFrame) -> np.ndarray:
        x = df[self.columns].astype(float).copy()
        for c in self.columns:
            if c in LOG_FEATURES:
                x[c] = np.log1p(x[c].clip(lower=0))
        return x.to_numpy()

    def fit(self, df: pd.DataFrame) -> FeaturePreprocessor:
        self.scaler.fit(self._transform_raw(df))
        return self

    def transform(self, df: pd.DataFrame) -> np.ndarray:
        return np.clip(self.scaler.transform(self._transform_raw(df)), -8, 8).astype(np.float32)

    def frame(self, df: pd.DataFrame) -> pd.DataFrame:
        return pd.DataFrame(self.transform(df), index=df.index, columns=self.columns)
