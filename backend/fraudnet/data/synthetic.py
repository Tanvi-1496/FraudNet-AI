"""Seeded synthetic financial transaction generator with ground-truth fraud rings.

Why synthetic: public fraud datasets either lack device / IP / ring ground truth
(e.g. card-transaction datasets) or anonymise away the entity graph. To *measure*
fraud-ring detection we need to know which accounts belong to which ring.

The generator is deliberately not "easy". Alongside the fraud typologies it injects
confounders that make legitimate behaviour look superficially suspicious:

* households sharing one device (legitimate device sharing),
* carrier-grade NAT IPs shared by hundreds of unrelated customers,
* business accounts with legitimate fan-in (invoices) and fan-out (payroll),
* legitimate customers who occasionally use high-risk merchant categories,
* scam *victims* (legitimate accounts) that transfer money into rings,
* "careful" rings that never reuse devices or IPs,
* lone account-takeover fraud with no ring structure,
* fraud accounts that also make ordinary card payments (camouflage).

Everything produced here is SYNTHETIC. Names and IP addresses are fabricated
(IPs come from the private 10.0.0.0/8 range) and must never be presented as real data.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from fraudnet.config import HIGH_RISK_MERCHANT_CATEGORIES, SyntheticConfig

FIRST_NAMES = [
    "Aarav",
    "Aditi",
    "Alex",
    "Amara",
    "Ana",
    "Arjun",
    "Ben",
    "Chen",
    "Chloe",
    "Daniel",
    "Diya",
    "Elena",
    "Ethan",
    "Fatima",
    "Felix",
    "Grace",
    "Hana",
    "Ishaan",
    "Isla",
    "Jamal",
    "Jia",
    "Jonas",
    "Kabir",
    "Kai",
    "Lara",
    "Leo",
    "Lina",
    "Luca",
    "Maya",
    "Mei",
    "Mira",
    "Noah",
    "Nora",
    "Omar",
    "Priya",
    "Rahul",
    "Riya",
    "Rosa",
    "Sam",
    "Sara",
    "Sofia",
    "Tara",
    "Theo",
    "Uma",
    "Victor",
    "Wei",
    "Yara",
    "Yusuf",
    "Zara",
    "Zoe",
]
LAST_NAMES = [
    "Agarwal",
    "Ahmed",
    "Bauer",
    "Brown",
    "Carter",
    "Chen",
    "Costa",
    "Das",
    "Dubois",
    "Evans",
    "Fischer",
    "Garcia",
    "Gupta",
    "Haddad",
    "Hughes",
    "Ito",
    "Iyer",
    "Jensen",
    "Khan",
    "Kim",
    "Kumar",
    "Lee",
    "Lopez",
    "Martin",
    "Mehta",
    "Meyer",
    "Moreau",
    "Nair",
    "Novak",
    "Okafor",
    "Patel",
    "Rao",
    "Reddy",
    "Rossi",
    "Sato",
    "Schmidt",
    "Shah",
    "Silva",
    "Singh",
    "Smith",
    "Suzuki",
    "Tan",
    "Taylor",
    "Walker",
    "Wang",
    "Wilson",
    "Wong",
    "Yadav",
    "Zhang",
]

MERCHANT_CATEGORIES = {
    # category: (share of merchants, mean amount)
    "groceries": (0.20, 45.0),
    "restaurants": (0.16, 30.0),
    "fuel": (0.08, 55.0),
    "electronics": (0.07, 260.0),
    "fashion": (0.10, 80.0),
    "travel": (0.06, 420.0),
    "utilities": (0.06, 110.0),
    "healthcare": (0.06, 95.0),
    "subscriptions": (0.08, 15.0),
    "crypto_exchange": (0.03, 600.0),
    "gift_cards": (0.04, 150.0),
    "money_transfer": (0.03, 350.0),
    "online_gambling": (0.03, 120.0),
}

TYPOLOGIES = ("circular_flow", "fan_out_mules", "pass_through_chain", "smurfing")


@dataclass
class SyntheticDataset:
    customers: pd.DataFrame
    accounts: pd.DataFrame
    devices: pd.DataFrame
    ips: pd.DataFrame
    merchants: pd.DataFrame
    transactions: pd.DataFrame
    rings: pd.DataFrame  # ground truth, for evaluation only

    def summary(self) -> dict:
        tx = self.transactions
        return {
            "customers": len(self.customers),
            "accounts": len(self.accounts),
            "fraud_accounts": int(self.accounts["is_fraud"].sum()),
            "devices": len(self.devices),
            "ips": len(self.ips),
            "merchants": len(self.merchants),
            "transactions": len(tx),
            "fraud_transactions": int(tx["is_fraud"].sum()),
            "rings": len(self.rings),
        }


class _Builder:
    """Mutable state used while generating; turned into DataFrames at the end."""

    def __init__(self, cfg: SyntheticConfig):
        self.cfg = cfg
        self.rng = np.random.default_rng(cfg.seed)
        self.start = pd.Timestamp(cfg.start_date)
        self.customers: list[dict] = []
        self.accounts: list[dict] = []
        self.devices: list[dict] = []
        self.ips: list[dict] = []
        self.tx: list[dict] = []
        self.rings: list[dict] = []
        # per-customer infrastructure
        self.cust_devices: dict[str, list[str]] = {}
        self.cust_ips: dict[str, list[str]] = {}
        self.cust_mobile_ip: dict[str, str] = {}

    # ---------- entity factories ----------
    def new_device(self, kind: str | None = None) -> str:
        did = f"DEV-{len(self.devices) + 1:05d}"
        kind = kind or self.rng.choice(["mobile", "mobile", "mobile", "desktop", "tablet"])
        os_name = {"mobile": ["Android", "iOS"], "desktop": ["Windows", "macOS", "Linux"], "tablet": ["iPadOS", "Android"]}[kind]
        self.devices.append({"device_id": did, "device_type": kind, "os": str(self.rng.choice(os_name))})
        return did

    def new_ip(self, ip_type: str) -> str:
        n = len(self.ips) + 1
        block = {"residential": 1, "cgnat": 100, "vpn": 250, "hosting": 251}[ip_type]
        addr = f"10.{block}.{(n // 250) % 250}.{n % 250 + 1}"
        iid = f"IP-{n:05d}"
        self.ips.append({"ip_id": iid, "ip_address": addr, "ip_type": ip_type})
        return iid

    def new_customer(self, join_day: float, segment: str = "personal", kyc: float | None = None, synthetic_identity: bool = False) -> str:
        cid = f"CUS-{len(self.customers) + 1:05d}"
        r = self.rng
        name = f"{r.choice(FIRST_NAMES)} {r.choice(LAST_NAMES)}"
        if segment == "business":
            name = f"{r.choice(LAST_NAMES)} {r.choice(['Traders', 'Logistics', 'Studio', 'Foods', 'Labs', 'Retail'])} Ltd"
        if kyc is None:
            kyc = float(np.clip(r.beta(8, 2), 0, 1))
        self.customers.append(
            {
                "customer_id": cid,
                "name": name,
                "segment": segment,
                "kyc_score": round(kyc, 3),
                "joined_at": self.start + pd.Timedelta(days=float(join_day)),
                "synthetic_identity": synthetic_identity,  # ground truth only
            }
        )
        return cid

    def new_account(self, cid: str, open_day: float, account_type: str = "personal") -> str:
        aid = f"ACC-{len(self.accounts) + 1:06d}"
        self.accounts.append(
            {
                "account_id": aid,
                "customer_id": cid,
                "account_type": account_type,
                "opened_at": self.start + pd.Timedelta(days=float(open_day)),
                "open_day": float(open_day),
                "is_fraud": 0,
                "ring_id": None,
                "fraud_type": None,
            }
        )
        return aid

    # ---------- helpers ----------
    def ts(self, day: float, hour: float | None = None, night_owl: bool = False) -> float:
        """Timestamp expressed as fractional days since start (converted in bulk at the end)."""
        if hour is None:
            centre = 1.5 if night_owl else 14.0
            hour = float(np.clip(self.rng.normal(centre, 4), 0, 23.99)) if not night_owl else float(self.rng.normal(centre, 2.5)) % 24
        return float(np.floor(day)) + hour / 24.0

    def add_tx(self, ts, tx_type, amount, src=None, dst=None, merchant=None, device=None, ip=None, fraud=0, ring=None, channel=None):
        self.tx.append(
            {
                "timestamp": ts,
                "tx_type": tx_type,
                "src_account": src,
                "dst_account": dst,
                "merchant_id": merchant,
                "amount": round(float(max(amount, 1.0)), 2),
                "device_id": device,
                "ip_id": ip,
                "channel": channel or ("card" if tx_type == "payment" else "online"),
                "is_fraud": int(fraud),
                "ring_id": ring,
            }
        )

    def infra(self, cid: str) -> tuple[str, str]:
        r = self.rng
        dev = str(r.choice(self.cust_devices[cid]))
        if cid in self.cust_mobile_ip and r.random() < 0.5:
            ip = self.cust_mobile_ip[cid]
        else:
            ip = str(r.choice(self.cust_ips[cid]))
        return dev, ip


def _build_merchants(b: _Builder) -> pd.DataFrame:
    cats = list(MERCHANT_CATEGORIES)
    shares = np.array([MERCHANT_CATEGORIES[c][0] for c in cats])
    shares = shares / shares.sum()
    rows = []
    for i in range(b.cfg.n_merchants):
        cat = str(b.rng.choice(cats, p=shares))
        rows.append(
            {
                "merchant_id": f"MER-{i + 1:04d}",
                "name": f"{b.rng.choice(LAST_NAMES)} {cat.replace('_', ' ').title()} #{i + 1}",
                "category": cat,
                "is_high_risk": cat in HIGH_RISK_MERCHANT_CATEGORIES,
            }
        )
    return pd.DataFrame(rows)


def generate(cfg: SyntheticConfig | None = None) -> SyntheticDataset:
    cfg = cfg or SyntheticConfig()
    b = _Builder(cfg)
    r = b.rng
    D = cfg.days
    merchants = _build_merchants(b)
    low_risk_merchants = merchants.loc[~merchants.is_high_risk, "merchant_id"].to_numpy()
    high_risk_merchants = merchants.loc[merchants.is_high_risk, "merchant_id"].to_numpy()
    merchant_mean = {m: MERCHANT_CATEGORIES[c][1] for m, c in zip(merchants.merchant_id, merchants.category, strict=False)}

    cgnat_ips = [b.new_ip("cgnat") for _ in range(cfg.cgnat_ip_count)]
    vpn_exit_ips = [b.new_ip("vpn") for _ in range(12)]  # commercial VPN exits shared by many legit users

    # ---------------- legitimate customers ----------------
    legit_accounts: list[tuple[str, str, float]] = []  # (account, customer, open_day)
    business_accounts: list[str] = []
    for _ in range(cfg.n_customers):
        existing = r.random() < cfg.existing_customer_share
        join_day = -float(r.uniform(30, 900)) if existing else float(r.uniform(0, D - 4))
        segment = "business" if r.random() < cfg.business_share else "personal"
        cid = b.new_customer(join_day, segment)
        b.cust_devices[cid] = [b.new_device() for _ in range(1 if r.random() < 0.6 else 2)]
        b.cust_ips[cid] = [b.new_ip("residential")]
        if r.random() < cfg.cgnat_user_share:
            b.cust_mobile_ip[cid] = str(r.choice(cgnat_ips))
        elif r.random() < 0.08:  # privacy-conscious legit customer on a commercial VPN exit node
            b.cust_mobile_ip[cid] = str(r.choice(vpn_exit_ips))
        n_acc = 1 if (segment == "business" or r.random() < 0.82) else 2
        for k in range(n_acc):
            open_day = max(join_day, 0.0) + (0 if k == 0 else float(r.uniform(0, 40)))
            if open_day >= D - 1:
                continue
            aid = b.new_account(cid, min(open_day, D - 2) if join_day >= 0 else join_day, "business" if segment == "business" else "personal")
            legit_accounts.append((aid, cid, max(open_day, 0.0)))
            if segment == "business":
                business_accounts.append(aid)

    # households: legitimately shared devices between pairs of customers
    personal_cids = [c["customer_id"] for c in b.customers if c["segment"] == "personal"]
    n_households = int(len(personal_cids) * cfg.household_share / 2)
    hh = r.choice(personal_cids, size=n_households * 2, replace=False).reshape(-1, 2)
    for c1, c2 in hh:
        shared = b.new_device("tablet")
        b.cust_devices[c1].append(shared)
        b.cust_devices[c2].append(shared)
        b.cust_ips[c2].append(b.cust_ips[c1][0])  # same home connection

    business_set = set(business_accounts)
    personal_accounts = [a for a, c, _ in legit_accounts if a not in business_set]
    acc_customer = {a["account_id"]: a["customer_id"] for a in b.accounts}
    acc_open = {a: d for a, _, d in legit_accounts}

    # social graph for P2P: contacts mostly within a local "neighbourhood" of the account list
    contacts: dict[str, list[str]] = {}
    n_pa = len(personal_accounts)
    for i, a in enumerate(personal_accounts):
        k = int(r.integers(*cfg.p2p_contacts))
        idx = (i + r.integers(-60, 60, size=k)) % n_pa
        far = r.random(k) < 0.15
        idx[far] = r.integers(0, n_pa, size=int(far.sum()))
        contacts[a] = [personal_accounts[j] for j in idx if personal_accounts[j] != a]

    # ---------------- legitimate activity ----------------
    for aid, cid, open_day in legit_accounts:
        active = D - open_day
        if active <= 1:
            continue
        is_business = aid in business_set
        fav = r.choice(low_risk_merchants, size=int(r.integers(4, 14)), replace=False)
        gambler = r.random() < 0.06  # legit users of high-risk categories
        owl = r.random() < 0.08  # night-shift workers
        cash_user = r.random() < 0.10  # e.g. market traders depositing cash takings
        pay_rate = r.lognormal(np.log(0.35 if is_business else 0.12), 0.5)
        for _ in range(r.poisson(pay_rate * active)):
            day = r.uniform(open_day, D)
            m = str(r.choice(high_risk_merchants)) if (gambler and r.random() < 0.25) else str(r.choice(fav))
            dev, ip = b.infra(cid)
            b.add_tx(b.ts(day, night_owl=owl), "payment", r.lognormal(np.log(merchant_mean[m]), 0.6), src=aid, merchant=m, device=dev, ip=ip)
        if cash_user:
            for _ in range(r.poisson(0.05 * active)):
                b.add_tx(b.ts(r.uniform(open_day, D)), "deposit", float(r.uniform(200, 990)), dst=aid, channel="cash")
        # monthly income
        first = open_day + r.uniform(0, 30)
        for day in np.arange(first, D, 30.0):
            b.add_tx(b.ts(day, 9), "deposit", r.lognormal(np.log(9000 if is_business else 2600), 0.3), dst=aid, channel="bank_transfer")
        if is_business:
            # legit fan-in: customers paying invoices; legit fan-out: payroll
            payers = r.choice(personal_accounts, size=int(r.integers(8, 30)), replace=False)
            for _ in range(r.poisson(0.25 * active)):
                p = str(r.choice(payers))
                if acc_open.get(p, 0) > D - 1:
                    continue
                day = r.uniform(max(open_day, acc_open.get(p, 0)), D)
                dev, ip = b.infra(acc_customer[p])
                b.add_tx(b.ts(day), "transfer", r.lognormal(np.log(220), 0.7), src=p, dst=aid, device=dev, ip=ip)
            staff = r.choice(personal_accounts, size=int(r.integers(3, 9)), replace=False)
            for day in np.arange(open_day + r.uniform(0, 30), D, 30.0):
                dev, ip = b.infra(cid)
                for s in staff:
                    if acc_open.get(str(s), 0) <= day:
                        b.add_tx(b.ts(day, 10), "transfer", r.lognormal(np.log(2100), 0.25), src=aid, dst=str(s), device=dev, ip=ip)
        else:
            for _ in range(r.poisson(0.035 * active)):
                if not contacts.get(aid):
                    break
                to = str(r.choice(contacts[aid]))
                day = r.uniform(max(open_day, acc_open.get(to, 0)), D)
                dev, ip = b.infra(cid)
                b.add_tx(b.ts(day, night_owl=owl), "transfer", r.lognormal(np.log(110), 0.8), src=aid, dst=to, device=dev, ip=ip)
            for _ in range(r.poisson(0.02 * active)):
                dev, ip = b.infra(cid)
                b.add_tx(b.ts(r.uniform(open_day, D)), "withdrawal", r.lognormal(np.log(150), 0.5), src=aid, device=dev, ip=ip, channel="atm")

    # rent: legit monthly transfers to landlords (landlords legitimately collect from many payers)
    landlords = r.choice(personal_accounts, size=max(1, len(personal_accounts) // 40), replace=False)
    for aid in r.choice(personal_accounts, size=int(0.3 * len(personal_accounts)), replace=False):
        aid, ll = str(aid), str(r.choice(landlords))
        if aid == ll:
            continue
        rent = r.lognormal(np.log(850), 0.3)
        lo = max(acc_open[aid], acc_open[ll])
        for day in np.arange(lo + r.uniform(0, 30), D, 30.0):
            dev, ip = b.infra(acc_customer[aid])
            b.add_tx(b.ts(day), "transfer", rent, src=aid, dst=ll, device=dev, ip=ip)

    # legit fast forwarders (e.g. pooling family money): received funds often move on within hours
    forwarders = set(map(str, r.choice(personal_accounts, size=int(0.15 * len(personal_accounts)), replace=False)))
    for row in [x for x in b.tx if x["tx_type"] == "transfer" and x["dst_account"] in forwarders]:
        f = row["dst_account"]
        if r.random() < 0.6 and contacts.get(f):
            to = str(r.choice(contacts[f]))
            day = row["timestamp"] + float(r.uniform(1, 20)) / 24
            if day < D and to != f:
                dev, ip = b.infra(acc_customer[f])
                b.add_tx(day, "transfer", row["amount"] * float(r.uniform(0.7, 1.0)), src=f, dst=to, device=dev, ip=ip)

    # ---------------- fraud rings ----------------
    def mark(aid: str, ring: str | None, ftype: str) -> None:
        acc = b.accounts[int(aid.split("-")[1]) - 1]
        acc["is_fraud"], acc["ring_id"], acc["fraud_type"] = 1, ring, ftype

    for ri in range(cfg.n_rings):
        ring_id = f"GT-RING-{ri + 1:03d}"
        size = int(r.integers(cfg.ring_size_min, cfg.ring_size_max + 1))
        start = float(r.uniform(4, D - 9))
        duration = float(min(r.uniform(7, 30), D - start - 0.5))
        careful = r.random() < cfg.careful_ring_share
        typologies = list(r.choice(TYPOLOGIES, size=int(r.integers(2, 4)), replace=False))
        shared_devs = [b.new_device("mobile") for _ in range(int(r.integers(1, 4)))]
        shared_ips = [b.new_ip(str(r.choice(["vpn", "hosting"]))) for _ in range(int(r.integers(1, 3)))]

        members: list[str] = []
        member_cust: dict[str, str] = {}
        for _ in range(size):
            open_day = max(0.0, start - float(r.uniform(5, 60)))  # "sleeper" accounts build history first
            cid = b.new_customer(open_day - float(r.uniform(0, 5)), kyc=float(np.clip(r.beta(6, 2.5), 0, 1)), synthetic_identity=True)
            b.cust_devices[cid] = [b.new_device()]
            b.cust_ips[cid] = [b.new_ip("residential")]
            aid = b.new_account(cid, open_day)
            members.append(aid)
            member_cust[aid] = cid
            acc_open[aid] = open_day
        # some rings recruit existing legitimate customers as money mules
        if r.random() < 0.3:
            for m in r.choice(personal_accounts, size=int(r.integers(1, 3)), replace=False):
                m = str(m)
                if m in member_cust:
                    continue
                members.append(m)
                member_cust[m] = acc_customer[m]
        for m in members:
            mark(m, ring_id, "ring_member")

        def rinfra(aid: str) -> tuple[str, str]:
            if not careful and r.random() < 0.7:
                return str(r.choice(shared_devs)), str(r.choice(shared_ips))
            return b.infra(member_cust[aid])

        def t_in(lo=0.0, hi=1.0):
            return start + duration * float(r.uniform(lo, hi))

        # camouflage: ordinary, legitimate-looking life from account opening onwards
        for m in members:
            if m in acc_customer and acc_open.get(m, 0) < start - 60:
                continue  # recruited existing customer: already has a real history
            lo = acc_open.get(m, 0)
            hi = min(D, start + duration + float(r.uniform(5, 40)))
            fav = r.choice(low_risk_merchants, size=int(r.integers(4, 10)), replace=False)
            for _ in range(r.poisson(r.lognormal(np.log(0.1), 0.4) * max(hi - lo, 0.0))):
                mm = str(r.choice(fav))
                day = float(r.uniform(lo, hi))
                dev, ip = rinfra(m) if start <= day <= start + duration else b.infra(member_cust[m])
                b.add_tx(b.ts(day), "payment", r.lognormal(np.log(merchant_mean[mm]), 0.6), src=m, merchant=mm, device=dev, ip=ip)
            for day in np.arange(lo + r.uniform(0, 30), hi, 30.0):
                b.add_tx(b.ts(day, 9), "deposit", r.lognormal(np.log(2300), 0.3), dst=m, channel="bank_transfer")

        collector = members[0]
        # victims send money into the ring (victims stay labelled legitimate)
        n_victims = int(r.integers(3, 12))
        victims = [str(v) for v in r.choice(personal_accounts, size=n_victims, replace=False) if acc_open.get(str(v), 0) < start]
        pot = 0.0
        for v in victims:
            amt = r.lognormal(np.log(450), 0.7)
            pot += amt
            dev, ip = b.infra(acc_customer[v])
            b.add_tx(b.ts(t_in(0, 0.6)), "transfer", amt, src=v, dst=collector, device=dev, ip=ip, fraud=1, ring=ring_id)

        def hop(day: float, src: str, dst: str | None, amt: float, kind="transfer", merchant=None):
            dev, ip = rinfra(src)
            # exact fractional day: preserves the ordering of chained hops (A->B then B->C)
            b.add_tx(
                float(day),
                kind,
                amt,
                src=src,
                dst=dst,
                merchant=merchant,
                device=dev,
                ip=ip,
                fraud=1,
                ring=ring_id,
                channel="atm" if kind == "withdrawal" else None,
            )

        def cash_out(day: float, src: str, amt: float):
            if r.random() < 0.6 and len(high_risk_merchants):
                hop(day, src, None, amt, "payment", str(r.choice(high_risk_merchants)))
            else:
                hop(day, src, None, amt, "withdrawal")

        base = max(pot, 1200.0)
        for typ in typologies:
            if typ == "circular_flow" and len(members) >= 3:
                cyc = list(r.permutation(members)[: int(r.integers(3, min(6, len(members)) + 1))])
                amt = base * float(r.uniform(0.15, 0.4))
                for _ in range(int(r.integers(2, 5))):
                    day = t_in(0.1, 0.9)
                    for i in range(len(cyc)):
                        day += float(r.uniform(0.05, 0.6))
                        hop(min(day, D - 0.01), cyc[i], cyc[(i + 1) % len(cyc)], amt)
                        amt *= float(r.uniform(0.95, 0.995))
            elif typ == "fan_out_mules":
                mules = [m for m in members if m != collector]
                day = t_in(0.3, 0.8)
                share = base * 0.9 / max(len(mules), 1)
                for m in mules:
                    d2 = min(day + float(r.uniform(0.02, 0.4)), D - 0.02)
                    hop(d2, collector, m, share * float(r.uniform(0.8, 1.2)))
                    cash_out(min(d2 + float(r.uniform(0.05, 1.5)), D - 0.01), m, share * 0.9)
            elif typ == "pass_through_chain":
                chain = list(r.permutation(members))
                amt = base * float(r.uniform(0.3, 0.7))
                day = t_in(0.2, 0.7)
                for i in range(len(chain) - 1):
                    day = min(day + float(r.uniform(0.03, 0.5)), D - 0.02)
                    hop(day, chain[i], chain[i + 1], amt)
                    amt *= float(r.uniform(0.9, 0.99))
                cash_out(min(day + 0.2, D - 0.01), chain[-1], amt * 0.95)
            elif typ == "smurfing":
                target = str(r.choice(members))
                for m in members:
                    for _ in range(int(r.integers(2, 6))):
                        b.add_tx(b.ts(t_in(0, 0.7)), "deposit", float(r.uniform(400, 990)), dst=m, channel="cash", fraud=1, ring=ring_id)
                    if m != target:
                        hop(t_in(0.7, 1.0), m, target, float(r.uniform(600, 2500)))
        b.rings.append(
            {
                "ring_id": ring_id,
                "size": len(members),
                "start_day": round(start, 2),
                "duration_days": round(duration, 2),
                "careful": careful,
                "typologies": ",".join(typologies),
                "members": ",".join(members),
            }
        )

    # ---------------- lone account-takeover fraud ----------------
    candidates = [a for a, c, d in legit_accounts if a not in business_accounts and b.accounts[int(a.split("-")[1]) - 1]["is_fraud"] == 0]
    for aid in r.choice(candidates, size=cfg.n_lone_fraudsters, replace=False):
        aid = str(aid)
        open_day = acc_open[aid]
        if open_day > D - 6:
            continue
        mark(aid, None, "account_takeover")
        ato_day = float(r.uniform(max(open_day + 2, 3), D - 2))
        dev, ip = b.new_device("desktop"), b.new_ip(str(r.choice(["vpn", "hosting"])))
        for _ in range(int(r.integers(3, 9))):
            day = min(ato_day + float(r.uniform(0, 1.5)), D - 0.01)
            hour = float(np.clip(r.normal(3, 2.5), 0, 23.9))
            if r.random() < 0.5:
                to = str(r.choice(personal_accounts))
                b.add_tx(b.ts(day, hour), "transfer", r.lognormal(np.log(1200), 0.5), src=aid, dst=to, device=dev, ip=ip, fraud=1)
            else:
                b.add_tx(
                    b.ts(day, hour), "payment", r.lognormal(np.log(700), 0.5), src=aid, merchant=str(r.choice(high_risk_merchants)), device=dev, ip=ip, fraud=1
                )

    # ---------------- assemble ----------------
    tx = pd.DataFrame(b.tx)
    tx = tx[tx["timestamp"] < D].sort_values("timestamp", kind="stable").reset_index(drop=True)
    tx["timestamp"] = (b.start + pd.to_timedelta(tx["timestamp"], unit="D")).dt.round("s")
    tx.insert(0, "transaction_id", [f"TX-{i + 1:07d}" for i in range(len(tx))])
    tx["currency"] = "USD"
    accounts = pd.DataFrame(b.accounts).drop(columns=["open_day"])
    customers = pd.DataFrame(b.customers)
    return SyntheticDataset(
        customers=customers,
        accounts=accounts,
        devices=pd.DataFrame(b.devices),
        ips=pd.DataFrame(b.ips),
        merchants=merchants,
        transactions=tx,
        rings=pd.DataFrame(b.rings),
    )
