# Limit HTTPS

By default agents can reach any public website over HTTPS. With a session
running, run these on the host.

See the current policy:

```bash
cd your_project_folder
t3-pod https --list
```

Allow only the hosts you name:

```bash
t3-pod https --set github.com pypi.org files.pythonhosted.org \
    api.anthropic.com platform.claude.com
```

Claude needs the last two. Or allow only the agents' own services:

```bash
t3-pod https --agents-only
```

Go back to the policy you launched with:

```bash
t3-pod https --reset
```

These changes last for the session. To start with a list every time, launch
with it:

```bash
t3-pod --allow github.com pypi.org files.pythonhosted.org \
    api.anthropic.com platform.claude.com
```

Details: [Control outbound HTTPS](../how-to/https-policy.md).
