# Security

MailBaffle handles a login password and, if you enable blocking, access to your mailbox. Reports about vulnerabilities are therefore very welcome, in English or German.

## Reporting a vulnerability

Please do not open a public issue. Use “Report a vulnerability” in the “Security” tab of this repository on GitHub. The report is then only visible to the maintainer.

Helpful details are the affected version or commit, the steps to reproduce the problem and what an attacker could achieve. Please leave out real passwords, keys and mail addresses.

This is a spare-time project, so there is no guaranteed response time. Fixes are made for the current state of `main` only.

## Known limits

- The app is meant for a home network or VPN, not for the open internet.
- If port 8095 is directly reachable, the login limit per device can be bypassed. The overall limit of 50 failed attempts still applies. Binding the port to `127.0.0.1` closes this, see [README.md](README.md#security).
