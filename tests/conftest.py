import ipaddress
from collections.abc import Generator
from unittest.mock import patch

import pytest

from t3_pod import relay

# The test host's own address, whatever addresses the real host has.
OWN = ipaddress.IPv4Network("198.51.100.7/32")


@pytest.fixture(autouse=True)
def own_addresses() -> Generator[None]:
    with patch.object(relay, "own_addresses", return_value=[OWN]):
        yield
