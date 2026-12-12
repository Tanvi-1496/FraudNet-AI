"""Heterogeneous transaction-graph construction.

Node types
    ``account`` (prediction target), ``customer``, ``device``, ``ip``, ``merchant``

Relations (each also added in reverse so messages flow both ways)
    customer --owns--> account            (KYC ownership)
    account  --uses_device--> device      (device seen on a transaction initiated by the account)
    account  --uses_ip--> ip              (IP seen on a transaction initiated by the account)
    account  --transfers_to--> account    (aggregated account-to-account transfers)
    account  --pays--> merchant           (aggregated card / merchant payments)

Only relationships actually observed in the snapshot are created: no edges are invented.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
import torch
from torch_geometric.data import HeteroData

from fraudnet.features import Tables, account_entity_links

NODE_TYPES = ("account", "customer", "device", "ip", "merchant")
FORWARD_RELATIONS = (
    ("customer", "owns", "account"),
    ("account", "uses_device", "device"),
    ("account", "uses_ip", "ip"),
    ("account", "transfers_to", "account"),
    ("account", "pays", "merchant"),
)
REVERSE_NAME = {"owns": "owned_by", "uses_device": "device_of", "uses_ip": "ip_of", "transfers_to": "received_from", "pays": "paid_by"}
IP_TYPES = ("residential", "cgnat", "vpn", "hosting")
DEVICE_TYPES = ("mobile", "desktop", "tablet")


@dataclass
class GraphSnapshot:
    data: HeteroData
    index: dict[str, pd.Index]  # node type -> ids in tensor order
    cutoff: pd.Timestamp | None

    def account_pos(self, account_ids) -> np.ndarray:
        return self.index["account"].get_indexer(pd.Index(account_ids))


def _codes(index: pd.Index, values: pd.Series) -> np.ndarray:
    return index.get_indexer(values)


def build_hetero_graph(t: Tables, cutoff: pd.Timestamp | None, account_x: pd.DataFrame) -> GraphSnapshot:
    """Build a PyG ``HeteroData`` snapshot.

    ``account_x`` holds the (already pre-processed) account features, indexed by account_id,
    and defines the account node order.
    """
    tx = t.snapshot_tx(cutoff)
    acc_idx = pd.Index(account_x.index)
    dev_links, ip_links = account_entity_links(tx)
    dev_links = dev_links[dev_links["account_id"].isin(acc_idx)]
    ip_links = ip_links[ip_links["account_id"].isin(acc_idx)]

    acc_tab = t.accounts.set_index("account_id").reindex(acc_idx)
    cust_idx = pd.Index(acc_tab["customer_id"].dropna().unique())
    dev_idx = pd.Index(dev_links["device_id"].unique())
    ip_idx = pd.Index(ip_links["ip_id"].unique())
    pays = tx[(tx["tx_type"] == "payment") & tx["src_account"].isin(acc_idx)]
    pay_links = pays.groupby(["src_account", "merchant_id"])["amount"].agg(["size", "sum"]).reset_index()
    mer_idx = pd.Index(t.merchants["merchant_id"])

    data = HeteroData()
    data["account"].x = torch.tensor(account_x.to_numpy(np.float32))

    cust = t.customers.set_index("customer_id").reindex(cust_idx)
    n_acc_per_cust = acc_tab.groupby("customer_id").size().reindex(cust_idx).fillna(0)
    data["customer"].x = torch.tensor(np.c_[cust["kyc_score"].fillna(0.5), np.log1p(n_acc_per_cust)].astype(np.float32))

    dtype = t.devices.set_index("device_id")["device_type"].reindex(dev_idx)
    d_acc = dev_links.groupby("device_id")["account_id"].nunique().reindex(dev_idx)
    d_tx = dev_links.groupby("device_id")["n_tx"].sum().reindex(dev_idx)
    data["device"].x = torch.tensor(np.c_[np.log1p(d_acc), np.log1p(d_tx), *[(dtype == k).to_numpy() for k in DEVICE_TYPES]].astype(np.float32)).reshape(
        len(dev_idx), 2 + len(DEVICE_TYPES)
    )

    itype = t.ips.set_index("ip_id")["ip_type"].reindex(ip_idx)
    i_acc = ip_links.groupby("ip_id")["account_id"].nunique().reindex(ip_idx)
    i_tx = ip_links.groupby("ip_id")["n_tx"].sum().reindex(ip_idx)
    data["ip"].x = torch.tensor(np.c_[np.log1p(i_acc), np.log1p(i_tx), *[(itype == k).to_numpy() for k in IP_TYPES]].astype(np.float32)).reshape(
        len(ip_idx), 2 + len(IP_TYPES)
    )

    m_tx = pay_links.groupby("merchant_id")["size"].sum().reindex(mer_idx).fillna(0)
    m_acc = pay_links.groupby("merchant_id")["src_account"].nunique().reindex(mer_idx).fillna(0)
    hr = t.merchants.set_index("merchant_id")["is_high_risk"].reindex(mer_idx).astype(float)
    data["merchant"].x = torch.tensor(np.c_[hr, np.log1p(m_tx), np.log1p(m_acc)].astype(np.float32))

    transfers = tx[(tx["tx_type"] == "transfer") & tx["src_account"].isin(acc_idx) & tx["dst_account"].isin(acc_idx)]
    tr = transfers.groupby(["src_account", "dst_account"])["amount"].agg(["size", "sum"]).reset_index()

    owned = acc_tab["customer_id"].dropna()
    edges = {
        ("customer", "owns", "account"): (_codes(cust_idx, owned), _codes(acc_idx, owned.index.to_series())),
        ("account", "uses_device", "device"): (_codes(acc_idx, dev_links["account_id"]), _codes(dev_idx, dev_links["device_id"])),
        ("account", "uses_ip", "ip"): (_codes(acc_idx, ip_links["account_id"]), _codes(ip_idx, ip_links["ip_id"])),
        ("account", "transfers_to", "account"): (_codes(acc_idx, tr["src_account"]), _codes(acc_idx, tr["dst_account"])),
        ("account", "pays", "merchant"): (_codes(acc_idx, pay_links["src_account"]), _codes(mer_idx, pay_links["merchant_id"])),
    }
    for (s, r, d), (si, di) in edges.items():
        ok = (si >= 0) & (di >= 0)
        ei = torch.tensor(np.vstack([si[ok], di[ok]]).astype(np.int64))
        data[s, r, d].edge_index = ei
        data[d, REVERSE_NAME[r], s].edge_index = ei.flip(0)

    index = {"account": acc_idx, "customer": cust_idx, "device": dev_idx, "ip": ip_idx, "merchant": mer_idx}
    return GraphSnapshot(data=data, index=index, cutoff=cutoff)


def graph_schema() -> dict:
    """Machine-readable description of the graph schema (served by the API / docs)."""
    rels = []
    for s, r, d in FORWARD_RELATIONS:
        rels.append({"source": s, "relation": r, "target": d, "reverse": REVERSE_NAME[r]})
    return {
        "node_types": list(NODE_TYPES),
        "relations": rels,
        "node_features": {
            "account": "23 behavioural features (see FEATURE_DESCRIPTIONS)",
            "customer": "kyc_score, log(#accounts)",
            "device": "log(#accounts), log(#transactions), device-type one-hot",
            "ip": "log(#accounts), log(#transactions), ip-type one-hot (residential/cgnat/vpn/hosting)",
            "merchant": "high-risk flag, log(#payments), log(#paying accounts)",
        },
    }
