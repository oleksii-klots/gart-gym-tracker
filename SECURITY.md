# Security policy

## Supported versions

The latest `1.x` release line is supported (the `1.0.0` line once tagged). Earlier versions do not
receive security fixes.

## Reporting a vulnerability

Report vulnerabilities privately through GitHub vulnerability reporting: open the repository's
**Security** tab and choose **Report a vulnerability**. Do not open a public issue for a suspected
vulnerability.

Please include the affected version, steps to reproduce and any relevant configuration with secrets
removed.

## Scope notes

- **Self-hosted instances**: the default deployment has no authentication. Keep it on a local
  network or behind an authenticating reverse proxy; the project does not ship a login layer.
- **Optional AI coach**: the coach reads its key from `GYM_AI_*` environment variables. Keys are
  never echoed back or committed, and you should not paste real keys into reports or logs.
- **Static site and offline PWA**: the landing site and the browser app served from `/app/`.

Out of scope: an operator's own hosting configuration (proxies, TLS termination, firewalls).
