"""In-process scoring engine shared by all API requests.

The engine keeps the transaction tables, the trained models and the latest scores in
memory. New transactions (single submissions or CSV uploads) go through a **micro-batch**
cycle under a lock:

    validate -> persist -> append to in-memory graph -> re-score all accounts
    -> score the new transactions -> raise alerts -> persist account scores

This is near-real-time (seconds per batch), not stream processing: there is no message
broker, and ring detection is re-run on demand rather than continuously.
"""

from __future__ import annotations

import logging
import threading
import uuid
from datetime import datetime

import pandas as pd
from sqlalchemy import insert, select, text, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Account, Alert, AppSetting, Device, FraudRing, IPAddress, Merchant, RingMember, Transaction, utcnow
from fraudnet.config import RingConfig
from fraudnet.explain import explainer as xai
from fraudnet.features import BEHAVIOUR_FEATURES, FEATURE_DESCRIPTIONS, Tables
from fraudnet.rings.detector import detect_rings
from fraudnet.scoring import Predictor, ScoreResult, risk_tier, score_transactions

log = logging.getLogger("fraudnet.engine")

DEFAULT_SETTINGS = {
    "production_model": None,  # filled from metrics.json
    "high_threshold": None,  # filled from the production model's validation threshold
    "critical_threshold": 0.85,
    "alert_threshold": 0.6,
    "ring_candidate_threshold": 0.35,
    "ring_score_threshold": 50.0,
}


def load_tables(db: Session) -> Tables:
    bind = db.get_bind()

    def q(sql):
        return pd.read_sql(text(sql), bind)

    accounts = q("SELECT account_id, customer_id, account_type, opened_at, gt_is_fraud AS is_fraud, gt_ring_id AS ring_id FROM accounts")
    accounts["is_fraud"] = accounts["is_fraud"].fillna(0).astype(int)
    accounts["opened_at"] = pd.to_datetime(accounts["opened_at"])
    customers = q("SELECT customer_id, kyc_score FROM customers")
    devices = q("SELECT device_id, device_type FROM devices")
    ips = q("SELECT ip_id, ip_type, ip_address FROM ip_addresses")
    merchants = q("SELECT merchant_id, name, category, is_high_risk FROM merchants")
    merchants["is_high_risk"] = merchants["is_high_risk"].astype(bool)
    tx = q(
        "SELECT transaction_id, timestamp, tx_type, src_account, dst_account, merchant_id, amount, device_id, ip_id, channel, "
        "COALESCE(gt_is_fraud, 0) AS is_fraud FROM transactions ORDER BY timestamp"
    )
    tx["timestamp"] = pd.to_datetime(tx["timestamp"])
    return Tables(accounts, customers, devices, ips, merchants, tx)


class Engine:
    def __init__(self):
        self.lock = threading.RLock()
        self.tables: Tables | None = None
        self.predictor: Predictor | None = None
        self.result: ScoreResult | None = None
        self.settings: dict = dict(DEFAULT_SETTINGS)
        self.loaded_at: datetime | None = None
        self.last_batch: dict | None = None

    # ------------------------------------------------------------------ lifecycle
    @property
    def ready(self) -> bool:
        return self.result is not None

    def load(self, db: Session) -> None:
        with self.lock:
            s = get_settings()
            self.predictor = Predictor(s.artifact_dir)
            self.tables = load_tables(db)
            self._load_settings(db)
            self.result = self.predictor.score(self.tables)
            self.loaded_at = utcnow()
            log.info("engine loaded: %d accounts, %d transactions", len(self.tables.accounts), len(self.tables.transactions))

    def _load_settings(self, db: Session) -> None:
        row = db.get(AppSetting, "risk")
        merged = dict(DEFAULT_SETTINGS)
        if row:
            merged.update(row.value)
        prod = merged.get("production_model") or self.predictor.production_model
        merged["production_model"] = prod
        if merged.get("high_threshold") is None:
            merged["high_threshold"] = round(self.predictor.threshold(prod), 4)
        self.settings = merged

    def save_settings(self, db: Session, values: dict) -> dict:
        with self.lock:
            merged = {**self.settings, **{k: v for k, v in values.items() if k in DEFAULT_SETTINGS and v is not None}}
            if "production_model" in values and values["production_model"] and "high_threshold" not in values:
                merged["high_threshold"] = round(self.predictor.threshold(merged["production_model"]), 4)
            row = db.get(AppSetting, "risk")
            if row:
                row.value = merged
            else:
                db.add(AppSetting(key="risk", value=merged))
            self.settings = merged
            self.persist_account_scores(db)
            db.commit()
            return merged

    # ------------------------------------------------------------------ scores
    @property
    def risk(self) -> pd.Series:
        return self.result.scores[self.settings["production_model"]]

    def tier(self, score: float) -> str:
        return risk_tier(score, self.settings["high_threshold"], self.settings["critical_threshold"])

    def persist_account_scores(self, db: Session, account_ids=None) -> None:
        scores = self.result.scores
        if account_ids is not None:
            scores = scores.loc[scores.index.intersection(list(account_ids))]
        prod = self.settings["production_model"]
        now = utcnow()
        rows = [
            {
                "b_id": aid,
                "risk_score": float(r[prod]),
                "risk_tier": self.tier(float(r[prod])),
                "model_scores": {k: round(float(v), 4) for k, v in r.items()},
                "scored_at": now,
            }
            for aid, r in scores.iterrows()
        ]
        if rows:  # ORM bulk UPDATE by primary key
            db.execute(
                update(Account),
                [
                    {
                        "account_id": r["b_id"],
                        "risk_score": r["risk_score"],
                        "risk_tier": r["risk_tier"],
                        "model_scores": r["model_scores"],
                        "scored_at": r["scored_at"],
                    }
                    for r in rows
                ],
            )

    # ------------------------------------------------------------------ ingestion
    def ingest(self, db: Session, clean: pd.DataFrame, source: str = "upload") -> dict:
        """Persist validated transactions, re-score, raise alerts. Returns a batch summary."""
        with self.lock:
            t = self.tables
            start = utcnow()
            clean = clean.copy()
            # transaction ids: keep provided ones that are new, generate otherwise
            existing = set(t.transactions["transaction_id"])
            gen = clean["transaction_id"].isna()
            clean.loc[gen, "transaction_id"] = [f"TXL-{uuid.uuid4().hex[:12].upper()}" for _ in range(int(gen.sum()))]
            dup = clean["transaction_id"].isin(existing)
            skipped = int(dup.sum())
            clean = clean[~dup]
            if clean.empty:
                return {"inserted": 0, "skipped_existing": skipped, "alerts": [], "transactions": []}

            # entities: create unknown accounts / devices / IPs / merchants
            known_acc = set(t.accounts["account_id"])
            new_acc = (set(clean["src_account"].dropna()) | set(clean["dst_account"].dropna())) - known_acc
            first_ts = (
                pd.concat(
                    [clean[["src_account", "timestamp"]].set_axis(["a", "ts"], axis=1), clean[["dst_account", "timestamp"]].set_axis(["a", "ts"], axis=1)]
                )
                .dropna()
                .groupby("a")["ts"]
                .min()
            )
            acc_rows = [
                {"account_id": a, "customer_id": None, "account_type": "personal", "opened_at": first_ts[a].to_pydatetime(), "data_source": source}
                for a in sorted(new_acc)
            ]
            known_dev = set(t.devices["device_id"])
            dev_rows = [{"device_id": d, "device_type": "unknown", "os": "unknown"} for d in sorted(set(clean["device_id"].dropna()) - known_dev)]
            ip_lookup = dict(zip(t.ips["ip_address"], t.ips["ip_id"], strict=False))
            ip_rows = []
            for addr in sorted(set(clean["ip_address"].dropna()) - set(ip_lookup)):
                iid = f"IPL-{uuid.uuid4().hex[:10].upper()}"
                ip_lookup[addr] = iid
                ip_rows.append({"ip_id": iid, "ip_address": addr, "ip_type": "unknown"})
            clean["ip_id"] = clean["ip_address"].map(ip_lookup)
            known_mer = set(t.merchants["merchant_id"])
            mer_rows = [
                {"merchant_id": m, "name": m, "category": "unknown", "is_high_risk": False} for m in sorted(set(clean["merchant_id"].dropna()) - known_mer)
            ]
            for model, rows in ((Account, acc_rows), (Device, dev_rows), (IPAddress, ip_rows), (Merchant, mer_rows)):
                if rows:
                    db.execute(insert(model), rows)

            cols = ["transaction_id", "timestamp", "tx_type", "src_account", "dst_account", "merchant_id", "amount", "device_id", "ip_id", "channel"]
            new_tx = clean[cols].copy()
            new_tx["timestamp"] = pd.to_datetime(new_tx["timestamp"])
            new_tx["is_fraud"] = 0

            # update in-memory tables
            if acc_rows:
                t.accounts = pd.concat(
                    [t.accounts, pd.DataFrame(acc_rows)[["account_id", "customer_id", "account_type", "opened_at"]].assign(is_fraud=0, ring_id=None)],
                    ignore_index=True,
                )
                t.accounts["opened_at"] = pd.to_datetime(t.accounts["opened_at"])
            if dev_rows:
                t.devices = pd.concat([t.devices, pd.DataFrame(dev_rows)[["device_id", "device_type"]]], ignore_index=True)
            if ip_rows:
                t.ips = pd.concat([t.ips, pd.DataFrame(ip_rows)], ignore_index=True)
            if mer_rows:
                t.merchants = pd.concat([t.merchants, pd.DataFrame(mer_rows)], ignore_index=True)
            t.transactions = pd.concat([t.transactions, new_tx], ignore_index=True).sort_values("timestamp", kind="stable").reset_index(drop=True)

            # re-score accounts, then the new transactions
            before = self.risk.copy()
            self.result = self.predictor.score(t)
            risk = self.risk
            tx_scores = score_transactions(t, risk, risk_cut=self.settings["high_threshold"]).reindex(new_tx["transaction_id"])
            now = utcnow()
            tx_rows = []
            for r in new_tx.itertuples(index=False):
                sc = tx_scores.loc[r.transaction_id]
                tx_rows.append(
                    {
                        "transaction_id": r.transaction_id,
                        "timestamp": r.timestamp.to_pydatetime(),
                        "tx_type": r.tx_type,
                        "src_account": r.src_account if isinstance(r.src_account, str) else None,
                        "dst_account": r.dst_account if isinstance(r.dst_account, str) else None,
                        "merchant_id": r.merchant_id if isinstance(r.merchant_id, str) else None,
                        "amount": float(r.amount),
                        "currency": "USD",
                        "channel": r.channel or "online",
                        "device_id": r.device_id if isinstance(r.device_id, str) else None,
                        "ip_id": r.ip_id if isinstance(r.ip_id, str) else None,
                        "data_source": source,
                        "risk_score": float(sc["risk_score"]),
                        "reason_mask": int(sc["reason_mask"]),
                        "scored_at": now,
                    }
                )
            db.execute(insert(Transaction), tx_rows)
            self.persist_account_scores(db)

            # alerts
            alerts = []
            thr = self.settings["alert_threshold"]
            for row in tx_rows:
                if row["risk_score"] >= thr:
                    acct = row["src_account"] or row["dst_account"]
                    alerts.append(
                        Alert(
                            alert_type="transaction",
                            severity=self.tier(row["risk_score"]) if row["risk_score"] >= self.settings["high_threshold"] else "medium",
                            title=f"High-risk {row['tx_type']} {row['transaction_id']}",
                            description=f"{row['tx_type'].title()} of {row['amount']:,.2f} USD scored {row['risk_score']:.0%}.",
                            risk_score=row["risk_score"],
                            transaction_id=row["transaction_id"],
                            account_id=acct,
                            source="live",
                        )
                    )
            high = self.settings["high_threshold"]
            touched = set(new_tx["src_account"].dropna()) | set(new_tx["dst_account"].dropna())
            for a in touched:
                if risk.get(a, 0) >= high and before.get(a, 0) < high:
                    alerts.append(
                        Alert(
                            alert_type="account",
                            severity=self.tier(float(risk[a])),
                            title=f"Account {a} escalated to {self.tier(float(risk[a]))} risk",
                            description=f"Risk rose from {before.get(a, 0):.0%} to {risk[a]:.0%} after new activity.",
                            risk_score=float(risk[a]),
                            account_id=a,
                            source="live",
                        )
                    )
            db.add_all(alerts)
            db.flush()
            self.last_batch = {"at": now.isoformat(), "inserted": len(tx_rows), "alerts": len(alerts), "seconds": round((utcnow() - start).total_seconds(), 2)}
            return {
                "inserted": len(tx_rows),
                "skipped_existing": skipped,
                "new_accounts": len(acc_rows),
                "processing_seconds": self.last_batch["seconds"],
                "alerts": [{"id": a.id, "title": a.title, "severity": a.severity, "risk_score": round(a.risk_score, 4)} for a in alerts],
                "transactions": [
                    {
                        "transaction_id": r["transaction_id"],
                        "risk_score": round(r["risk_score"], 4),
                        "risk_tier": self.tier(r["risk_score"]),
                        "reason_mask": r["reason_mask"],
                    }
                    for r in tx_rows[:200]
                ],
            }

    # ------------------------------------------------------------------ rings
    def run_ring_detection(self, db: Session) -> dict:
        with self.lock:
            cfg = RingConfig(candidate_threshold=self.settings["ring_candidate_threshold"], ring_score_threshold=self.settings["ring_score_threshold"])
            groups = detect_rings(self.tables, self.risk, cfg)
            previous = {
                r.ring_id: (r.review_status, set(m.account_id for m in db.scalars(select(RingMember).where(RingMember.ring_id == r.ring_id))))
                for r in db.scalars(select(FraudRing))
            }
            db.execute(RingMember.__table__.delete())
            db.execute(FraudRing.__table__.delete())
            write_rings(db, groups, self.risk, previous)
            return {"rings": sum(g["status"] == "ring" for g in groups), "watchlist": sum(g["status"] != "ring" for g in groups)}

    # ------------------------------------------------------------------ explanations
    def explain(self, account_id: str, model: str | None = None, ring: dict | None = None) -> dict:
        with self.lock:
            res, pred = self.result, self.predictor
            if account_id not in res.scores.index:
                raise KeyError(account_id)
            model = model or self.settings["production_model"]
            score = float(res.scores.loc[account_id, model])
            raw = res.features.loc[[account_id]]
            if model in pred.tabular:
                contrib = xai.tabular_contributions(model, pred.tabular[model], raw)
            else:
                pos = int(res.snapshot.account_pos([account_id])[0])
                contrib = xai.gnn_saliency(pred.gnn[model], res.snapshot, pos, BEHAVIOUR_FEATURES, raw.iloc[0])
            pos = int(res.snapshot.account_pos([account_id])[0])
            attention = xai.attention_neighbours(res.attention or {}, res.snapshot, pos, self.risk) if res.attention else []
            evidence = xai.graph_evidence(self.tables, account_id, self.risk, self.settings["high_threshold"], pred.max_entity_degree)
            tier = self.tier(score)
            label = pred.metrics["models"][model]["label"]
            return {
                "account_id": account_id,
                "model": model,
                "model_label": label,
                "risk_score": round(score, 4),
                "risk_tier": tier,
                "threshold": self.settings["high_threshold"],
                "model_scores": {k: round(float(v), 4) for k, v in res.scores.loc[account_id].items()},
                "feature_contributions": contrib,
                "attention_neighbours": attention,
                "graph_evidence": evidence,
                "ring": ring,
                "narrative": xai.narrative(account_id, score, tier, label, contrib["features"], evidence, ring, attention),
                "features": [
                    {"feature": f, "description": FEATURE_DESCRIPTIONS.get(f, f), "value": round(float(v), 4)} for f, v in res.features.loc[account_id].items()
                ],
            }


def write_rings(db: Session, groups: list[dict], risk: pd.Series, previous: dict | None = None) -> None:
    previous = previous or {}
    for g in groups:
        status = "open"
        members = set(g["members"])
        for _, (rs, pm) in previous.items():
            if pm and len(members & pm) / len(members | pm) >= 0.5:
                status = rs
                break
        db.add(
            FraudRing(
                ring_id=g["ring_id"],
                status=g["status"],
                severity=g["severity"],
                score=g["score"],
                size=g["size"],
                suspicious_transactions=g["suspicious_transactions"],
                suspicious_value=g["suspicious_value"],
                mean_member_risk=g["mean_member_risk"],
                typologies=list(g["typologies"]),
                evidence={k: v for k, v in g.items() if k not in {"members"}},
                first_seen=pd.Timestamp(g["first_seen"]).to_pydatetime() if g["first_seen"] else None,
                last_seen=pd.Timestamp(g["last_seen"]).to_pydatetime() if g["last_seen"] else None,
                review_status=status,
            )
        )
    db.flush()
    if groups:
        db.execute(
            insert(RingMember),
            [{"ring_id": g["ring_id"], "account_id": a, "risk_score": round(float(risk.get(a, 0.0)), 4)} for g in groups for a in g["members"]],
        )


engine = Engine()
