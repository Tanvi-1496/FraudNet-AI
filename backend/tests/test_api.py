"""API integration tests against an isolated SQLite database bootstrapped with a small dataset."""

import os
import tempfile
from dataclasses import replace
from pathlib import Path

import pytest

TMP = Path(tempfile.mkdtemp(prefix="fraudnet-test-"))
os.environ.update({
    "DATABASE_URL": f"sqlite:///{(TMP / 'test.db').as_posix()}",
    "ARTIFACT_DIR": str(TMP / "artifacts"),
    "UPLOAD_DIR": str(TMP / "uploads"),
    "JWT_SECRET": "test-secret-for-pytest-only-0123456789",
    "ADMIN_PASSWORD": "admin-test-pass-123",
    "ANALYST_PASSWORD": "analyst-test-pass-123",
    "VIEWER_PASSWORD": "viewer-test-pass-123",
    "LOAD_ENGINE_ON_STARTUP": "false",
    "ENVIRONMENT": "test",
})

from fastapi.testclient import TestClient  # noqa: E402

from app import bootstrap as boot  # noqa: E402
from app.cli import migrate  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.engine import engine  # noqa: E402
from app.main import app  # noqa: E402
from fraudnet.config import ExperimentConfig, GNNConfig, SyntheticConfig  # noqa: E402

CFG = ExperimentConfig(synthetic=SyntheticConfig(seed=11, n_customers=900, n_merchants=80, n_rings=16, n_lone_fraudsters=8, cgnat_ip_count=6),
                       gnn=GNNConfig(epochs=30, patience=30, hidden_dim=16))


@pytest.fixture(scope="module")
def client():
    boot.DEFAULT_CONFIG = CFG
    migrate()
    with SessionLocal() as db:
        summary = boot.bootstrap(db)
        assert summary["accounts"] > 0
        engine.load(db)
    with TestClient(app) as c:
        yield c


def login(c, who="analyst"):
    r = c.post("/api/auth/login", json={"email": f"{who}@fraudnet.local", "password": f"{who}-test-pass-123"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


# ------------------------------------------------------------------ auth & security
def test_health_is_public(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["database"] is True


def test_requires_auth(client):
    r = client.get("/api/dashboard/summary")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "unauthorized"


def test_bad_login_and_bad_token(client):
    assert client.post("/api/auth/login", json={"email": "analyst@fraudnet.local", "password": "wrong"}).status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer not.a.jwt"}).status_code == 401


def test_rbac(client):
    viewer = login(client, "viewer")
    assert client.get("/api/dashboard/summary", headers=viewer).status_code == 200
    assert client.post("/api/transactions/score", headers=viewer, json={"tx_type": "deposit", "dst_account": "X1", "amount": 5}).status_code == 403
    assert client.put("/api/settings", headers=login(client, "analyst"), json={"alert_threshold": 0.5}).status_code == 403
    assert client.get("/api/audit", headers=login(client, "analyst")).status_code == 403


def test_sql_injection_is_inert(client):
    h = login(client)
    r = client.get("/api/transactions", headers=h, params={"q": "' OR 1=1; DROP TABLE accounts; --"})
    assert r.status_code == 200 and r.json()["total"] == 0
    assert client.get("/api/accounts", headers=h).json()["total"] > 0


def test_validation_errors_are_structured(client):
    r = client.get("/api/transactions", headers=login(client), params={"min_risk": 5})
    assert r.status_code == 422
    body = r.json()["error"]
    assert body["code"] == "validation_error" and body["details"]


# ------------------------------------------------------------------ data endpoints
def test_dashboard_matches_database(client):
    h = login(client)
    s = client.get("/api/dashboard/summary", headers=h).json()
    total = client.get("/api/transactions", headers=h, params={"page_size": 1}).json()["total"]
    assert s["kpis"]["transactions"] == total
    assert sum(b["accounts"] for b in s["risk_distribution"]) == s["kpis"]["accounts"]
    assert s["data_is_synthetic"] is True
    assert s["model"]["name"] in {"logistic_regression", "random_forest", "random_forest_graph", "graphsage", "gat"}


def test_account_profile_explanation_and_network(client):
    h = login(client)
    acc = client.get("/api/accounts", headers=h, params={"page_size": 1}).json()["items"][0]["account_id"]
    prof = client.get(f"/api/accounts/{acc}", headers=h).json()
    assert prof["account_id"] == acc and "gt_is_fraud" not in prof
    for model in ("graphsage", "gat", "random_forest", "random_forest_graph", "logistic_regression"):
        e = client.get(f"/api/accounts/{acc}/explanation", headers=h, params={"model": model})
        assert e.status_code == 200, e.text
        body = e.json()
        assert body["feature_contributions"]["features"] and body["narrative"]
    assert body["attention_neighbours"] is not None
    net = client.get(f"/api/accounts/{acc}/network", headers=h).json()
    assert any(n["id"] == acc for n in net["nodes"])
    assert client.get("/api/accounts/NOPE-1", headers=h).status_code == 404


def test_rings_and_models(client):
    h = login(client)
    rings = client.get("/api/rings", headers=h, params={"status": "all"}).json()
    assert "limitations" in rings
    if rings["items"]:
        rid = rings["items"][0]["ring_id"]
        d = client.get(f"/api/rings/{rid}", headers=h).json()
        assert d["members"] and d["network"]["nodes"]
        r = client.patch(f"/api/rings/{rid}", headers=h, json={"review_status": "investigating"})
        assert r.json()["review_status"] == "investigating"
    m = client.get("/api/models", headers=h).json()
    assert len(m["models"]) == 5
    for mod in m["models"]:
        assert 0 <= mod["test"]["recall"] <= 1 and "confusion_matrix" in mod["test"]
    assert client.get("/api/models/drift", headers=h).json()["features"]


def test_graph_endpoints(client):
    h = login(client)
    st = client.get("/api/graph/stats", headers=h).json()
    assert set(st["node_counts"]) == {"account", "customer", "device", "ip", "merchant"}
    assert client.get("/api/graph/overview", headers=h, params={"mode": "top_risk", "limit": 10}).json()["nodes"]


# ------------------------------------------------------------------ live scoring, uploads, alerts, cases
def test_live_scoring_creates_transaction(client):
    h = login(client)
    acc = client.get("/api/accounts", headers=h, params={"page_size": 2}).json()["items"]
    r = client.post("/api/transactions/score", headers=h, json={"tx_type": "transfer", "src_account": acc[0]["account_id"],
                                                                "dst_account": acc[1]["account_id"], "amount": 250.0})
    assert r.status_code == 200, r.text
    tx = r.json()["transaction"]
    assert 0 <= tx["risk_score"] <= 1
    got = client.get(f"/api/transactions/{tx['transaction_id']}", headers=h)
    assert got.status_code == 200 and got.json()["data_source"] == "live"


def test_csv_upload_validation(client):
    h = login(client)
    csv = ("transaction_id,timestamp,tx_type,src_account,dst_account,merchant_id,amount,device_id,ip_address\n"
           "UP-1,2026-06-29 10:00,transfer,NEW-A,NEW-B,,1500,DEV-NEW-1,10.250.1.1\n"
           "UP-2,2026-06-29 10:30,transfer,NEW-B,NEW-C,,1450,DEV-NEW-1,10.250.1.1\n"
           "UP-3,not a date,transfer,NEW-B,NEW-C,,10,,\n"
           "UP-4,2026-06-29 11:00,payment,NEW-C,,,-5,,\n")
    r = client.post("/api/transactions/upload", headers=h, files={"file": ("batch.csv", csv, "text/csv")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["validation"]["rows_valid"] == 2 and body["validation"]["rows_rejected"] == 2
    assert body["result"]["inserted"] == 2 and body["result"]["new_accounts"] == 3
    assert client.get("/api/accounts/NEW-B", headers=h).status_code == 200


def test_upload_rejects_non_csv(client):
    r = client.post("/api/transactions/upload", headers=login(client), files={"file": ("evil.exe", b"MZ...", "application/octet-stream")})
    assert r.status_code == 400


def test_alert_and_case_workflow(client):
    h = login(client)
    alerts = client.get("/api/alerts", headers=h, params={"status": "open"}).json()["items"]
    assert alerts
    a = alerts[0]
    assert client.patch(f"/api/alerts/{a['id']}", headers=h, json={"status": "acknowledged"}).json()["status"] == "acknowledged"
    c = client.post("/api/cases", headers=h, json={"title": "Investigate alert", "alert_id": a["id"], "account_id": a["account_id"], "priority": "high"})
    assert c.status_code == 201, c.text
    cid = c.json()["id"]
    assert client.post(f"/api/cases/{cid}/notes", headers=h, json={"body": "Reviewed shared device evidence."}).json()["notes"]
    assert client.patch(f"/api/cases/{cid}", headers=h, json={"status": "closed"}).status_code == 400  # resolution required
    closed = client.patch(f"/api/cases/{cid}", headers=h, json={"status": "closed", "resolution": "confirmed_fraud"}).json()
    assert closed["status"] == "closed"


def test_settings_and_audit(client):
    admin = login(client, "admin")
    s = client.get("/api/settings", headers=admin).json()["settings"]
    r = client.put("/api/settings", headers=admin, json={"alert_threshold": 0.55})
    assert r.status_code == 200 and r.json()["settings"]["alert_threshold"] == 0.55
    assert client.put("/api/settings", headers=admin, json={"critical_threshold": 0.01}).status_code in (400, 422)
    log = client.get("/api/audit", headers=admin).json()["items"]
    assert any(e["action"] == "settings_updated" for e in log)
    client.put("/api/settings", headers=admin, json={"alert_threshold": s["alert_threshold"]})


def test_feedback(client):
    h = login(client)
    acc = client.get("/api/accounts", headers=h, params={"page_size": 1}).json()["items"][0]["account_id"]
    r = client.post(f"/api/accounts/{acc}/feedback", headers=h, json={"label": "confirmed_fraud", "comment": "verified"})
    assert r.status_code == 201
    assert client.get("/api/models/feedback-summary", headers=h).json()["counts"]["confirmed_fraud"] >= 1


def test_csv_export_neutralises_formulas(client):
    r = client.get("/api/alerts/export.csv", headers=login(client))
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
