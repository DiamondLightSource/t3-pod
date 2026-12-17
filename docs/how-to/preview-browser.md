# Use the preview browser

T3's preview panel shows web pages beside your threads. It works with the
dedicated image from t3-pod 0.2.1, but not yet in devcontainers
([issue 66](https://github.com/DiamondLightSource/t3-pod/issues/66)).

:::{warning}
**Don't log in to anything in the preview panel.** Agents in the workspace can
read its cookies and use your login. Use your ordinary desktop browser for any
site that needs an account.
:::

Open the preview panel in T3 and enter an address:

- **A server in the workspace**, such as `http://127.0.0.1:8000`.
- **A public page**, which must use HTTPS and be allowed by the
  [HTTPS rules](https-policy.md).

To open a workspace server in your desktop browser instead,
[forward its port](tcp-relay.md).

## Limits

- T3's browser-control tools for agents are turned off, and t3-pod locks that
  setting.
- Cookies and other browser data survive stopping and starting the session. By
  default they are lost when the container is recreated or reset. With
  `--strict` they survive that too, including `t3-pod reset`.
- If the browser hangs, restart the session with `t3-pod stop`, then `t3-pod`.
- T3's separate HTML render check may not load scripts from public sites.

See the [security model](../explanations/security-model.md) for how the
browser is contained.
