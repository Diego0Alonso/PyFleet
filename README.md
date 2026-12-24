<p align="center">
  <img src="docs/icon.svg" width="112" height="112" alt="PyFleet">
</p>

<h1 align="center">PyFleet</h1>

<p align="center">
  <strong>One dashboard for your Python bots and services.</strong><br>
  Upload a project, run it on your own server, and follow its console from your browser.
</p>

<p align="center">
  <a href="#quick-start"><strong>Install with Docker</strong></a>
  &nbsp;·&nbsp;
  <a href="docs/GUIDE.md">User guide</a>
  &nbsp;·&nbsp;
  <a href="docs/PROXMENUX.md">Proxmox VE</a>
  &nbsp;·&nbsp;
  <a href="README.es.md">Español</a>
</p>

<p align="center">
  <img src="docs/dashboard.png" width="100%" alt="PyFleet showing five sample services and the live console of a queue monitor">
</p>

## Features

- **Upload a project** as a `.py` file, folder, or ZIP. PyFleet creates a virtual environment for each service and installs dependencies from `requirements.txt`.
- **Control each process** from your browser. Start, stop, or restart services and check CPU and memory usage.
- **Talk to running scripts** over WebSockets. Send commands through the live console or pause the output while the program keeps running.
- **Choose Python 3.12 or 3.14** and configure Playwright, Selenium with Chromium, FFmpeg, or custom packages.
- **Keep state across restarts.** Each service has persistent storage, encrypted environment variables, and private files under `/run/secrets/`.

## Quick start

For a new installation on Linux AMD64, run the [PyFleet image](https://github.com/Diego0Alonso/PyFleet/pkgs/container/pyfleet) with Docker.

```sh
docker run -d --name pyfleet --init --restart unless-stopped \
  --security-opt=no-new-privileges --cap-drop ALL \
  --cap-add CHOWN --cap-add DAC_OVERRIDE --cap-add FOWNER \
  --cap-add KILL --cap-add SETGID --cap-add SETUID \
  -p 127.0.0.1:8080:8080 -v pyfleet_proyectos:/data -v pyfleet_claves:/vault \
  ghcr.io/diego0alonso/pyfleet:latest
```

To build from source instead, run this command in the repository root.

```sh
docker compose up -d --build
```

Open [PyFleet](http://127.0.0.1:8080) and create the administrator account. Registration closes after the first account is created. You can switch between English and Spanish from the header.

To try it out, select **New service → Folder**, choose [examples/bot](examples/bot), and enable **Start after creation**. Send `ping` in the console and the bot will reply with `pong`.

## On your server

The default installation only accepts local connections. For access from other devices, [set up HTTPS with Caddy](docs/GUIDE.md#server-deployment) or deploy to [Proxmox VE with ProxMenux](docs/PROXMENUX.md).

Only run trusted code. Services share the network and kernel. See how to [protect your data and back up your keys](docs/GUIDE.md#accounts-and-backups).

## Development

Follow the [development and testing guide](docs/GUIDE.md#development-and-testing) to run PyFleet with Python 3.14 and verify your changes.

## Security

Please [report vulnerabilities privately](SECURITY.md). Keep sensitive details out of public issues and pull requests.

## License

PyFleet is licensed under the [GNU Affero General Public License v3.0](LICENSE) (`AGPL-3.0-only`).
