"""Central, versioned experiment configuration.

Every number that influences data generation, splitting or training lives here so a
run is reproducible from (config, seed) alone. The resolved config is written next to
the metrics of every training run.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass(frozen=True)
class SyntheticConfig:
    seed: int = 42
    start_date: str = "2026-01-01"
    days: int = 180
    n_customers: int = 4200
    existing_customer_share: float = 0.45  # customers already active on day 0
    business_share: float = 0.05
    n_merchants: int = 320
    household_share: float = 0.12  # customers sharing a device with another customer (legit)
    cgnat_ip_count: int = 25  # carrier-grade NAT IPs shared by many legit users
    cgnat_user_share: float = 0.25
    n_rings: int = 60
    ring_size_min: int = 3
    ring_size_max: int = 11
    careful_ring_share: float = 0.3  # rings that avoid device reuse
    n_lone_fraudsters: int = 40  # account-takeover fraud, not part of a ring
    p2p_contacts: tuple[int, int] = (2, 7)


@dataclass(frozen=True)
class SplitConfig:
    train_end_day: int = 100  # accounts first active before this day -> train
    val_end_day: int = 130  # [train_end, val_end) -> validation; rest -> test


@dataclass(frozen=True)
class GNNConfig:
    hidden_dim: int = 64
    num_layers: int = 2
    dropout: float = 0.3
    lr: float = 0.005
    weight_decay: float = 5e-4
    epochs: int = 300
    patience: int = 40
    focal_gamma: float = 2.0
    gat_heads: int = 4


@dataclass(frozen=True)
class RingConfig:
    candidate_threshold: float = 0.35  # model risk needed to enter the candidate pool
    max_entity_degree: int = 15  # shared devices/IPs used by more accounts are treated as hubs
    min_ring_size: int = 3
    ring_score_threshold: float = 50.0
    min_typologies: int = 2
    max_cycle_length: int = 6


@dataclass(frozen=True)
class ExperimentConfig:
    synthetic: SyntheticConfig = field(default_factory=SyntheticConfig)
    split: SplitConfig = field(default_factory=SplitConfig)
    gnn: GNNConfig = field(default_factory=GNNConfig)
    rings: RingConfig = field(default_factory=RingConfig)
    seed: int = 42

    def to_dict(self) -> dict:
        return asdict(self)


DEFAULT_CONFIG = ExperimentConfig()

HIGH_RISK_MERCHANT_CATEGORIES = ("crypto_exchange", "gift_cards", "money_transfer", "online_gambling")
