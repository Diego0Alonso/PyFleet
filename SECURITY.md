# Security

PyFleet is a free, open-source project for running Python services on your own server. Thanks for helping keep PyFleet and its users safe.

## Reporting a vulnerability

Open the [Security tab](https://github.com/Diego0Alonso/PyFleet/security) and select **Report a vulnerability** to send a confidential report to the maintainer.

Please keep vulnerability details out of public issues, pull requests, and discussions until a fix is available or we agree on disclosure. If the reporting button is missing, you can open a [general issue](https://github.com/Diego0Alonso/PyFleet/issues/new) asking how to contact the maintainer securely. Leave out the affected feature, reproduction steps, logs, and screenshots.

Please include the following details.

- The PyFleet version or commit, operating system, and deployment method. For Docker or Proxmox, include the relevant versions and whether you use a reverse proxy.
- The access required to reproduce the problem, such as an unauthenticated browser, a signed-in session, or a running service.
- Minimal steps to reproduce it, what you expected, what happened, and what someone could access or change.

Use a disposable installation you control and dummy credentials. Remove secrets, cookies, private keys, and personal information from logs and screenshots. Never send your vault, live project data, or a full backup.

## What to report

- Someone can bypass sign-in, take over an existing administrator account, or keep using a revoked session through the API or WebSocket console.
- PyFleet exposes a saved credential in a response or sends a secret to the wrong service.
- A service running under the isolation broker can read another service’s private files or access the panel’s encryption key.
- An upload, ZIP extraction, or editor operation can write outside its intended project directory.
- The optional Proxmox notes integration lets a container perform unintended actions on the host.

## Expected behavior and limits

PyFleet runs Python code supplied by the administrator. Only run trusted projects and dependencies. Services share the network and kernel. Running the panel directly with `python src/app.py` also gives scripts the panel user’s permissions.

These cases alone are outside the scope of this policy.

- An administrator runs code through the panel, or a service reads its own assigned credentials and prints them to its console.
- Someone who already controls the host or has both the project and key volumes reads the stored data.
- A problem occurs only in a fork, an unofficial build, or a third-party product. Please report it to the relevant maintainer. If PyFleet’s own integration causes the exposure, we want to hear about it.

## Support, rewards, and warranty

Security fixes target the latest release. Before the first release, please check the latest commit on `main`. Older versions do not receive backports.

There is no bug bounty or other compensation. If you would like public credit for a fix, tell us how you would like to be named.

Reports are handled as time permits. There is no guaranteed response time, disclosure deadline, or commitment to fix a particular issue. Submitting a report creates no contract or service obligation.

PyFleet is provided as is. See sections 15 and 16 of the [GNU AGPL v3.0](LICENSE) for the warranty disclaimer and limitations of liability under applicable law.
