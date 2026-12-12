"""Unit tests for the ML core: data, features, graph, models, metrics, rings, scoring."""

import numpy as np
import pandas as pd
import pytest
import torch

from fraudnet.config import RingConfig
from fraudnet.data.synthetic import generate
from fraudnet.data.validation import validate_transactions
from fraudnet.features import BEHAVIOUR_FEATURES, GRAPH_FEATURES, Tables, all_features, behaviour_features
from fraudnet.graph.build import build_hetero_graph
from fraudnet.models.gnn import FocalLoss, HeteroGNN
from fraudnet.models.preprocess import FeaturePreprocessor
from fraudnet.rings.detector import analyse_group, detect_rings, evaluate_rings
from fraudnet.scoring import decode_reasons, score_transactions
from fraudnet.training.evaluate import best_f1_threshold, evaluate
from fraudnet.training.train import labels_at

from .conftest import SMALL


# ------------------------------------------------------------------ data
def test_generator_is_deterministic(small_dataset):
    again = generate(SMALL)
    pd.testing.assert_frame_equal(small_dataset.transactions, again.transactions)


def test_generator_schema_and_ground_truth(small_dataset):
    d = small_dataset
    assert d.transactions["transaction_id"].is_unique
    assert (d.transactions["amount"] > 0).all()
    assert d.transactions["timestamp"].is_monotonic_increasing
    assert d.accounts["is_fraud"].sum() > 0
    assert d.accounts["ring_id"].notna().sum() > 0
    assert d.ips["ip_address"].str.startswith("10.").all(), "synthetic IPs must stay in private 10.0.0.0/8"
    # every transfer references existing accounts
    acc = set(d.accounts["account_id"])
    tr = d.transactions[d.transactions["tx_type"] == "transfer"]
    assert set(tr["src_account"]) <= acc and set(tr["dst_account"]) <= acc


def test_validation_rejects_and_cleans():
    raw = pd.DataFrame(
        {
            "transaction_id": ["A1", "A1", "A2", "A3", "A4", "A5", "A6"],
            "timestamp": ["2026-03-01 10:00", "2026-03-01 10:00", "not-a-date", "2026-03-01", "2026-03-02", "2026-03-02", "2026-03-03"],
            "tx_type": ["transfer", "transfer", "transfer", "transfer", "payment", "teleport", "deposit"],
            "amount": [100, 100, 5, -3, 20, 10, 50],
            "src_account": ["X", "X", "X", "X", "X", "X", None],
            "dst_account": ["Y", "Y", "Y", "Y", None, None, "Y"],
            "merchant_id": [None, None, None, None, None, None, None],
            "ip_address": ["10.0.0.1", "10.0.0.1", None, None, "bad ip!", None, None],
        }
    )
    clean, rep = validate_transactions(raw)
    assert rep.ok
    assert set(clean["transaction_id"]) == {"A1", "A6"}
    assert rep.duplicates_removed == 1
    reasons = {r["reason"] for r in rep.rejected}
    assert any("timestamp" in r for r in reasons)
    assert any("amount" in r for r in reasons)
    assert any("payment requires merchant_id" in r for r in reasons)
    assert any("tx_type" in r for r in reasons)


def test_validation_missing_required_column():
    _, rep = validate_transactions(pd.DataFrame({"amount": [1]}))
    assert not rep.ok and "timestamp" in rep.errors[0]


# ------------------------------------------------------------------ leakage
def test_snapshot_features_ignore_future(small_tables):
    t = small_tables
    cutoff = t.transactions["timestamp"].min() + pd.Timedelta(days=60)
    before = all_features(t, cutoff)
    future = t.transactions.iloc[[0]].copy()
    future["transaction_id"] = "FUTURE"
    future["timestamp"] = cutoff + pd.Timedelta(days=1)
    future["amount"] = 999999.0
    t2 = Tables(t.accounts, t.customers, t.devices, t.ips, t.merchants, pd.concat([t.transactions, future], ignore_index=True))
    after = all_features(t2, cutoff)
    pd.testing.assert_frame_equal(before, after)


def test_labels_hide_not_yet_observable_fraud(small_tables):
    t = small_tables
    early = t.transactions["timestamp"].min() + pd.Timedelta(days=10)
    lab = labels_at(t, early)
    assert lab.isna().sum() > 0  # some fraud accounts have not yet acted
    assert set(lab.dropna().unique()) <= {0.0, 1.0}


def test_feature_columns(small_tables):
    f = all_features(small_tables, None)
    assert list(f.columns) == BEHAVIOUR_FEATURES + GRAPH_FEATURES
    assert not f.isna().any().any()


# ------------------------------------------------------------------ graph + models
@pytest.fixture(scope="module")
def snapshot(small_tables):
    f = behaviour_features(small_tables, None)
    pre = FeaturePreprocessor(BEHAVIOUR_FEATURES).fit(f)
    return build_hetero_graph(small_tables, None, pre.frame(f))


def test_hetero_graph_structure(snapshot, small_tables):
    data = snapshot.data
    assert set(data.node_types) == {"account", "customer", "device", "ip", "merchant"}
    assert ("account", "transfers_to", "account") in data.edge_types
    assert ("account", "received_from", "account") in data.edge_types
    fwd = data["account", "transfers_to", "account"].edge_index
    rev = data["account", "received_from", "account"].edge_index
    assert torch.equal(fwd.flip(0), rev)
    n_pairs = small_tables.transactions.query("tx_type == 'transfer'").groupby(["src_account", "dst_account"]).ngroups
    assert fwd.shape[1] == n_pairs  # one aggregated edge per observed (src, dst) pair
    for nt in data.node_types:
        assert data[nt].x.shape[0] == len(snapshot.index[nt])


@pytest.mark.parametrize("conv", ["sage", "gat"])
def test_gnn_forward_and_backward(snapshot, conv):
    data = snapshot.data
    dims = {nt: data[nt].x.shape[1] for nt in data.node_types}
    model = HeteroGNN(dims, list(data.edge_types), hidden=16, conv=conv, heads=2)
    logits, att = model(data.x_dict, data.edge_index_dict, return_attention=True)
    assert logits.shape == (data["account"].num_nodes,)
    loss = FocalLoss()(logits, torch.zeros_like(logits))
    loss.backward()
    if conv == "gat":
        assert att and all(alpha.ndim == 1 for _, alpha in att.values())
    else:
        assert att == {}


def test_focal_loss_prefers_confident_correct():
    fl = FocalLoss(alpha=0.75, gamma=2.0)
    y = torch.tensor([1.0, 0.0])
    assert fl(torch.tensor([4.0, -4.0]), y) < fl(torch.tensor([-4.0, 4.0]), y)


def test_metrics_and_threshold():
    y = np.array([0, 0, 0, 1, 1])
    s = np.array([0.1, 0.2, 0.7, 0.8, 0.9])
    thr = best_f1_threshold(y, s)
    m = evaluate(y, s, thr)
    assert m["recall"] == 1.0 and m["confusion_matrix"]["fn"] == 0
    assert m["pr_auc"] == pytest.approx(1.0)
    assert 0 <= m["false_positive_rate"] <= 1


# ------------------------------------------------------------------ rings
def _toy_ring_tables():
    ts = pd.Timestamp("2026-02-01")
    accs = [f"R{i}" for i in range(4)] + ["L1", "L2"]
    tx = []
    k = 0
    for _rep in range(2):  # circular flow R0->R1->R2->R0 on a shared device
        for a, b in (("R0", "R1"), ("R1", "R2"), ("R2", "R0")):
            k += 1
            tx.append(
                dict(
                    transaction_id=f"T{k}",
                    timestamp=ts + pd.Timedelta(hours=k),
                    tx_type="transfer",
                    src_account=a,
                    dst_account=b,
                    merchant_id=None,
                    amount=1000 - k,
                    device_id="DSHARED",
                    ip_id="IPV",
                    channel="online",
                    is_fraud=1,
                )
            )
    k += 1
    tx.append(
        dict(
            transaction_id=f"T{k}",
            timestamp=ts + pd.Timedelta(hours=k),
            tx_type="transfer",
            src_account="R3",
            dst_account="R0",
            merchant_id=None,
            amount=500,
            device_id="DSHARED",
            ip_id="IPV",
            channel="online",
            is_fraud=1,
        )
    )
    k += 1
    tx.append(
        dict(
            transaction_id=f"T{k}",
            timestamp=ts,
            tx_type="transfer",
            src_account="L1",
            dst_account="L2",
            merchant_id=None,
            amount=50,
            device_id="DHOME",
            ip_id="IPH",
            channel="online",
            is_fraud=0,
        )
    )
    t = Tables(
        accounts=pd.DataFrame(
            {
                "account_id": accs,
                "customer_id": accs,
                "account_type": "personal",
                "opened_at": ts - pd.Timedelta(days=5),
                "is_fraud": [1, 1, 1, 1, 0, 0],
                "ring_id": ["G1"] * 4 + [None, None],
            }
        ),
        customers=pd.DataFrame({"customer_id": accs, "kyc_score": 0.8}),
        devices=pd.DataFrame({"device_id": ["DSHARED", "DHOME"], "device_type": "mobile"}),
        ips=pd.DataFrame({"ip_id": ["IPV", "IPH"], "ip_type": ["vpn", "residential"], "ip_address": ["10.250.0.1", "10.1.0.1"]}),
        merchants=pd.DataFrame({"merchant_id": ["M1"], "category": ["groceries"], "is_high_risk": [False]}),
        transactions=pd.DataFrame(tx),
    )
    risk = pd.Series({"R0": 0.9, "R1": 0.8, "R2": 0.85, "R3": 0.6, "L1": 0.05, "L2": 0.05})
    return t, risk


def test_ring_detector_finds_planted_ring():
    t, risk = _toy_ring_tables()
    groups = detect_rings(t, risk, RingConfig(min_ring_size=3))
    rings = [g for g in groups if g["status"] == "ring"]
    assert len(rings) == 1
    r = rings[0]
    assert set(r["members"]) == {"R0", "R1", "R2", "R3"}
    assert "circular_flow" in r["typologies"] and "shared_device" in r["typologies"]
    assert not ({"L1", "L2"} & set(r["members"]))
    ev = evaluate_rings(groups, t.accounts)
    assert ev["ring_recall"] == 1.0 and ev["ring_precision"] == 1.0


def test_group_without_typologies_is_not_a_ring():
    t, risk = _toy_ring_tables()
    info = analyse_group(t, ["L1", "L2", "R3"], risk, RingConfig())
    assert info["n_typologies"] < 2 or info["score"] < 50


# ------------------------------------------------------------------ transaction scoring
def test_transaction_rules_have_no_lookahead(small_tables):
    t = small_tables
    risk = pd.Series(0.0, index=t.accounts["account_id"])
    full = score_transactions(t, risk)
    cut = t.transactions["timestamp"].quantile(0.5)
    t_early = Tables(t.accounts, t.customers, t.devices, t.ips, t.merchants, t.transactions[t.transactions["timestamp"] < cut])
    early = score_transactions(t_early, risk)
    pd.testing.assert_series_equal(full.loc[early.index, "risk_score"], early["risk_score"], check_names=False)


def test_decode_reasons():
    assert [r["code"] for r in decode_reasons(0b101)] == ["sender_risk", "amount_anomaly"]
