# Grant TCP access to a device (prototype)

By default there are no TCP device grants. From a **host** terminal, inspect
the running project and grant one numeric IPv4 address and TCP port. Replace
the documentation address below with an approved endpoint.

```bash
t3-pod tcp --project "$project"
t3-pod tcp --project "$project" --grant 192.0.2.1:5000
```

In the workspace, choose an unused loopback port and leave this running
while the client uses `127.0.0.1:9500`. The Unix socket name uses a hyphen
between the address and port.

```bash
socat TCP-LISTEN:9500,bind=127.0.0.1,reuseaddr,fork UNIX-CONNECT:/egress/tcp-192.0.2.1-5000
```

Withdraw access on the host to close active streams and remove the socket.
Stop the local listener with Ctrl-C. Restarting the workspace drops grants.

```bash
t3-pod tcp --project "$project" --revoke 192.0.2.1:5000
```

Any workspace process can exchange arbitrary bytes with the granted service
from the host's network identity. **Granting the host's own LAN or bridge
address can expose host services to every process in the workspace.**
Only approve trusted endpoints. A proxy
or forwarding service could provide wider access. The host rejects loopback,
link-local, multicast, reserved and 0/8 destinations. This separate path
adds no route and applies independently of the [HTTPS allowlist](https-policy.md).
The relay allows up to 32 connections per grant and closes on either side’s
EOF or after five minutes idle. Clients requiring TCP half-close need further testing.

See [](../explanations/comparison.md) for the open questions about LAN
device access at DLS.
