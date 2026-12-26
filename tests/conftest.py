import os

import pytest


@pytest.fixture(scope="session")
def postgres():
    if os.getenv("QUERYGUARD_TEST_POSTGRES") != "1":
        pytest.skip("Set QUERYGUARD_TEST_POSTGRES=1 for local PostgreSQL checks.")
