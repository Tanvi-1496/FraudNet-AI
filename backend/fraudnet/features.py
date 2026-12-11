"""Snapshot feature engineering.

Every function takes a ``cutoff`` and only looks at transactions strictly before it.
This is what makes the temporal evaluation leak-free: an account evaluated at the
validation cut-off never sees features computed from later transactions.

Two feature groups are produced:

* **behavioural** (``BEHAVIOUR_FEATURES``) – computed from an account's own transactions.
  These are what a classic tabular fraud model sees.
* **graph** (``GRAPH_FEATURES``) – hand-engineered relational features (shared devices,
  shared IPs, PageRank, counterparty composition). Used by the "Random Forest + graph
  features" baseline to show how much engineered structure helps before using GNNs.
"""

from __future__ import annotations

from dataclasses import dataclass

import networkx as nx
import numpy as np
import pandas as pd

BEHAVIOUR_FEATURES = [
    "account_age_days",
    "is_business",
    "kyc_score",
    "n_transfers_out",
    "n_transfers_in",
    "n_payments",
    "n_deposits",
    "n_withdrawals",
    "log_sum_out",
    "log_sum_in",
    "log_mean_out",
    "log_max_out",
    "n_out_counterparties",
    "n_in_counterparties",
    "night_share",
    "high_risk_merchant_share",
    "passthrough_ratio",
    "fast_out_share",
    "small_cash_deposits",
    "n_devices",
    "n_ips",
    "anonymising_ip_share",
    "tx_per_active_day",
]

GRAPH_FEATURES = [
    "max_accounts_per_device",
    "max_accounts_per_ip",
    "device_shared_neighbours",
    "ip_shared_neighbours",
    "transfer_pagerank",
    "transfer_degree",
    "new_counterparty_share",
    "reciprocal_counterparties",
]

FEATURE_DESCRIPTIONS = {
    "account_age_days": "Days since the account was opened",
    "is_business": "Business (1) or personal (0) account",
    "kyc_score": "Know-your-customer verification score (0–1)",
    "n_transfers_out": "Outgoing account-to-account transfers",
    "n_transfers_in": "Incoming account-to-account transfers",
    "n_payments": "Merchant payments",
    "n_deposits": "Deposits received",
    "n_withdrawals": "Cash withdrawals",
    "log_sum_out": "Total money sent out (log scale)",
    "log_sum_in": "Total money received (log scale)",
    "log_mean_out": "Average outgoing amount (log scale)",
    "log_max_out": "Largest outgoing amount (log scale)",
    "n_out_counterparties": "Distinct accounts sent money to",
    "n_in_counterparties": "Distinct accounts received money from",
    "night_share": "Share of outgoing activity between 00:00 and 05:59",
    "high_risk_merchant_share": "Share of payments to high-risk merchant categories",
    "passthrough_ratio": "Money out divided by money in",
    "fast_out_share": "Share of incoming transfers moved out again within 24 hours",
    "small_cash_deposits": "Cash deposits just under 1,000 (possible structuring)",
    "n_devices": "Distinct devices used",
    "n_ips": "Distinct IP addresses used",
    "anonymising_ip_share": "Share of activity from VPN / hosting IP addresses",
    "tx_per_active_day": "Transactions per active day (velocity)",
    "max_accounts_per_device": "Most accounts seen on any one of this account's devices",
    "max_accounts_per_ip": "Most accounts seen on any one of this account's IPs",
    "device_shared_neighbours": "Other accounts sharing a device with this account",
    "ip_shared_neighbours": "Other accounts sharing a non-hub IP with this account",
    "transfer_pagerank": "PageRank in the transfer network (x1000)",
    "transfer_degree": "Distinct transfer counterparties (in + out)",
    "new_counterparty_share": "Share of transfer counterparties opened < 30 days ago",
    "reciprocal_counterparties": "Counterparties with transfers in both directions",
}

ANONYMISING_IP_TYPES = ("vpn", "hosting")


@dataclass
class Tables:
    """The canonical in-memory tables the ML core works with."""

    accounts: pd.DataFrame  # account_id, customer_id, account_type, opened_at, [is_fraud]
    customers: pd.DataFrame  # customer_id, kyc_score
    devices: pd.DataFrame  # device_id, device_type
    ips: pd.DataFrame  # ip_id, ip_type
    merchants: pd.DataFrame  # merchant_id, category, is_high_risk
    transactions: pd.DataFrame  # transaction_id, timestamp, tx_type, src_account, dst_account, merchant_id, amount, device_id, ip_id, channel

    def snapshot_tx(self, cutoff: pd.Timestamp | None) -> pd.DataFrame:
        tx = self.transactions
        return tx if cutoff is None else tx[tx["timestamp"] < cutoff]

    def snapshot_accounts(self, cutoff: pd.Timestamp | None) -> pd.DataFrame:
        acc = self.accounts
        return acc if cutoff is None else acc[acc["opened_at"] < cutoff]


def _actor_rows(tx: pd.DataFrame) -> pd.DataFrame:
    """Rows attributing device/IP usage to the account that initiated the transaction."""
    actor = tx["src_account"].where(tx["src_account"].notna(), tx["dst_account"])
    out = pd.DataFrame({"account_id": actor, "device_id": tx["device_id"], "ip_id": tx["ip_id"], "timestamp": tx["timestamp"]})
    return out[out["account_id"].notna()]


def account_entity_links(tx: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(account, device, n_tx) and (account, ip, n_tx) usage tables."""
    a = _actor_rows(tx)
    dev = a.dropna(subset=["device_id"]).groupby(["account_id", "device_id"]).size().rename("n_tx").reset_index()
    ip = a.dropna(subset=["ip_id"]).groupby(["account_id", "ip_id"]).size().rename("n_tx").reset_index()
    return dev, ip


def behaviour_features(t: Tables, cutoff: pd.Timestamp | None) -> pd.DataFrame:
    tx = t.snapshot_tx(cutoff)
    acc = t.snapshot_accounts(cutoff)
    ref = cutoff if cutoff is not None else tx["timestamp"].max() + pd.Timedelta(seconds=1)
    f = pd.DataFrame(index=pd.Index(acc["account_id"], name="account_id"))
    f["account_age_days"] = ((ref - acc.set_index("account_id")["opened_at"]).dt.total_seconds() / 86400).clip(lower=0)
    f["is_business"] = (acc.set_index("account_id")["account_type"] == "business").astype(float)
    kyc = acc.merge(t.customers[["customer_id", "kyc_score"]], on="customer_id", how="left").set_index("account_id")["kyc_score"]
    f["kyc_score"] = kyc.fillna(0.5)

    out = tx[tx["src_account"].notna()]
    inc = tx[tx["dst_account"].notna()]
    transfers = tx[tx["tx_type"] == "transfer"]
    t_out, t_in = transfers.groupby("src_account"), transfers.groupby("dst_account")
    f["n_transfers_out"] = t_out.size()
    f["n_transfers_in"] = t_in.size()
    f["n_payments"] = tx[tx["tx_type"] == "payment"].groupby("src_account").size()
    f["n_deposits"] = tx[tx["tx_type"] == "deposit"].groupby("dst_account").size()
    f["n_withdrawals"] = tx[tx["tx_type"] == "withdrawal"].groupby("src_account").size()
    g_out = out.groupby("src_account")["amount"]
    sum_out, sum_in = g_out.sum(), inc.groupby("dst_account")["amount"].sum()
    f["log_sum_out"] = np.log1p(sum_out)
    f["log_sum_in"] = np.log1p(sum_in)
    f["log_mean_out"] = np.log1p(g_out.mean())
    f["log_max_out"] = np.log1p(g_out.max())
    f["n_out_counterparties"] = t_out["dst_account"].nunique()
    f["n_in_counterparties"] = t_in["src_account"].nunique()
    f["night_share"] = out.assign(night=out["timestamp"].dt.hour < 6).groupby("src_account")["night"].mean()

    pays = tx[tx["tx_type"] == "payment"].merge(t.merchants[["merchant_id", "is_high_risk"]], on="merchant_id", how="left")
    f["high_risk_merchant_share"] = pays.groupby("src_account")["is_high_risk"].mean()
    f["passthrough_ratio"] = (sum_out / sum_in.replace(0, np.nan)).clip(upper=5)

    # share of incoming transfers followed by any outgoing movement within 24h
    if len(transfers) and len(out):
        ins = transfers[["dst_account", "timestamp"]].rename(columns={"dst_account": "account_id"}).sort_values("timestamp")
        outs = out[["src_account", "timestamp"]].rename(columns={"src_account": "account_id", "timestamp": "out_ts"}).sort_values("out_ts")
        m = pd.merge_asof(ins, outs, left_on="timestamp", right_on="out_ts", by="account_id", direction="forward",
                          tolerance=pd.Timedelta(hours=24), allow_exact_matches=False)
        f["fast_out_share"] = m.assign(fast=m["out_ts"].notna()).groupby("account_id")["fast"].mean()
    else:
        f["fast_out_share"] = 0.0

    cash = tx[(tx["tx_type"] == "deposit") & (tx["channel"] == "cash") & tx["amount"].between(300, 999.99)]
    f["small_cash_deposits"] = cash.groupby("dst_account").size()

    actor = _actor_rows(tx)
    f["n_devices"] = actor.groupby("account_id")["device_id"].nunique()
    f["n_ips"] = actor.groupby("account_id")["ip_id"].nunique()
    anon_ips = set(t.ips.loc[t.ips["ip_type"].isin(ANONYMISING_IP_TYPES), "ip_id"])
    f["anonymising_ip_share"] = actor.assign(anon=actor["ip_id"].isin(anon_ips)).groupby("account_id")["anon"].mean()
    days_active = actor.assign(day=actor["timestamp"].dt.floor("D")).groupby("account_id")["day"].nunique()
    f["tx_per_active_day"] = actor.groupby("account_id").size() / days_active

    f = f.reindex(columns=BEHAVIOUR_FEATURES)
    return f.fillna(0.0).astype(float)


def graph_features(t: Tables, cutoff: pd.Timestamp | None, max_entity_degree: int = 15) -> pd.DataFrame:
    tx = t.snapshot_tx(cutoff)
    acc = t.snapshot_accounts(cutoff)
    ref = cutoff if cutoff is not None else tx["timestamp"].max() + pd.Timedelta(seconds=1)
    f = pd.DataFrame(index=pd.Index(acc["account_id"], name="account_id"))
    dev, ip = account_entity_links(tx)
    for links, key, prefix in ((dev, "device_id", "device"), (ip, "ip_id", "ip")):
        deg = links.groupby(key)["account_id"].nunique().rename("deg")
        l2 = links.merge(deg, left_on=key, right_index=True)
        f[f"max_accounts_per_{prefix}"] = l2.groupby("account_id")["deg"].max()
        small = l2[(l2["deg"] >= 2) & (l2["deg"] <= max_entity_degree)]
        pairs = small.merge(small, on=key)
        pairs = pairs[pairs["account_id_x"] != pairs["account_id_y"]]
        f[f"{prefix}_shared_neighbours"] = pairs.groupby("account_id_x")["account_id_y"].nunique()

    transfers = tx[tx["tx_type"] == "transfer"]
    edges = transfers.groupby(["src_account", "dst_account"]).size().reset_index(name="w")
    g = nx.DiGraph()
    g.add_nodes_from(f.index)
    g.add_weighted_edges_from(edges.itertuples(index=False, name=None))
    pr = nx.pagerank(g, alpha=0.85, weight="weight", max_iter=200, tol=1e-6) if g.number_of_edges() else {}
    f["transfer_pagerank"] = pd.Series(pr) * 1000
    und = pd.concat([edges[["src_account", "dst_account"]], edges[["dst_account", "src_account"]].set_axis(["src_account", "dst_account"], axis=1)])
    und = und.drop_duplicates()
    f["transfer_degree"] = und.groupby("src_account").size()
    opened = t.accounts.set_index("account_id")["opened_at"]
    und = und.assign(cp_new=((ref - und["dst_account"].map(opened)).dt.days < 30))
    f["new_counterparty_share"] = und.groupby("src_account")["cp_new"].mean()
    rev = edges.merge(edges, left_on=["src_account", "dst_account"], right_on=["dst_account", "src_account"])
    f["reciprocal_counterparties"] = rev.groupby("src_account_x").size()
    f = f.reindex(columns=GRAPH_FEATURES)
    return f.fillna(0.0).astype(float)


def all_features(t: Tables, cutoff: pd.Timestamp | None, max_entity_degree: int = 15) -> pd.DataFrame:
    return behaviour_features(t, cutoff).join(graph_features(t, cutoff, max_entity_degree))
