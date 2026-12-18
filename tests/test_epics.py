"""Opt-in EPICS Base soft IOC and libca test. See docs/how-to/run-tests.md."""

import os
import socket
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest

from t3_pod import relay

from .test_relay import namespace, session

HOST = "127.0.0.1"
POD = "127.0.0.2"


@pytest.mark.skipif(os.getenv("T3_TEST_EPICS") != "1", reason="needs aioca")
@pytest.mark.parametrize("forward", [True, False], ids=["forward", "grant"])
def test_ca(tmp_path: Path, forward: bool):
    # Two loopback addresses stand in for the host and pod network namespaces.
    server, listener = (POD, HOST) if forward else (HOST, POD)
    with socket.create_server((server, 0)) as probe:
        port = probe.getsockname()[1]
    pv = f"T3:{uuid4().hex}"
    db = tmp_path / "test.db"
    db.write_text(f'record(longin, "{pv}") {{ field(VAL, "42") }}\n')
    env = {k: v for k, v in os.environ.items() if not k.startswith("EPICS_")}
    env.update(
        EPICS_CA_AUTO_ADDR_LIST="NO",
        EPICS_CA_ADDR_LIST="",
        EPICS_CAS_INTF_ADDR_LIST=server,
        EPICS_CAS_SERVER_PORT=str(port),
        EPICS_CAS_AUTO_BEACON_ADDR_LIST="NO",
    )

    def listen(pid: int, port: int):
        return socket.create_server((POD, port))

    def connect(port: int):
        return socket.create_connection((POD, port), timeout=3)

    # Start only CA, without loading a PV Access server.
    start = "import sys, epicscorelibs.ioc as i; i.start_ioc(sys.argv[1]); input()"
    read = f"import aioca, asyncio; print(asyncio.run(aioca.caget('{pv}', timeout=20)))"
    with subprocess.Popen(
        [sys.executable, "-c", start, str(db)], env=env, stdin=subprocess.PIPE
    ) as ioc:
        try:
            with (
                namespace() as (endpoint, *_),
                patch.object(relay, "listen", listen),
                session() as (folder, _),
            ):
                endpoint.return_value.connect.side_effect = connect
                command = f"forward {port}" if forward else f"grant {HOST}:{port}"
                relay.request(folder, command)
                result = subprocess.run(
                    [sys.executable, "-c", read],
                    env=dict(env, EPICS_CA_NAME_SERVERS=f"{listener}:{port}"),
                    stdout=subprocess.PIPE,
                    text=True,
                    timeout=30,
                    check=True,
                )
                assert result.stdout.strip() == "42"
        finally:
            ioc.kill()
