import os
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from fraudnet.config import SyntheticConfig  # noqa: E402

SMALL = SyntheticConfig(seed=7, n_customers=450, n_merchants=60, n_rings=8, n_lone_fraudsters=6, cgnat_ip_count=5)


@pytest.fixture(scope="session")
def small_dataset():
    from fraudnet.data.synthetic import generate

    return generate(SMALL)


@pytest.fixture(scope="session")
def small_tables(small_dataset):
    from fraudnet.features import Tables

    d = small_dataset
    return Tables(d.accounts, d.customers, d.devices, d.ips, d.merchants, d.transactions)


def pytest_configure(config):
    os.environ.setdefault("PYTHONWARNINGS", "ignore")
