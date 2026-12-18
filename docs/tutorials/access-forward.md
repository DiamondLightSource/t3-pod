# Open a container's server on the host

A server in the container, such as a docs preview on port 8000, isn't
reachable from the host until you forward it. With a session running, run
these on the host.

Forward the container's port 8000 to the host's port 18000:

```bash
cd your_project_folder
t3-pod forward 8000:18000
```

Open <http://127.0.0.1:18000> in your browser. Clicking a `127.0.0.1` link in
T3 doesn't open it, so type or paste the address.

See the forwards, and remove one:

```bash
t3-pod forward
t3-pod forward --revoke 8000:18000
```

Any program on the host can use a forward, so remove it when you're done.

To forward at every launch:

```bash
t3-pod --forward 8000:18000
```

Details: [Forward a workspace server](../how-to/tcp-relay.md).
