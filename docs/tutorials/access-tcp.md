# Reach a device or internal host

By default agents can't reach private IP addresses. Grant TCP access to an
address, and the host makes the connection for them. With a session running,
run these on the host.

Grant SSH and Telnet to one device:

```bash
cd your_project_folder
t3-pod tcp --grant pmac-01:22,23
```

Agents can now connect to it, for example with `ssh pmac-01`. The dedicated
image has no SSH client: install one with `apt-get install openssh-client`. See what's granted:

```bash
t3-pod tcp
```

Take it away again, which also closes open connections:

```bash
t3-pod tcp --revoke pmac-01:22,23
```

To reach a service on your own host, grant `127.0.0.1` and its port, such as
`t3-pod tcp --grant 127.0.0.1:11434`.

To grant at every launch:

```bash
t3-pod --allow-ip pmac-01:22,23
```

Details: [Reach devices over TCP](../how-to/tcp-relay.md).
