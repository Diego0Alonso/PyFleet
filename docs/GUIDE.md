# PyFleet guide

[PyFleet](../README.md) · [Español](GUIDE.es.md)

## Quick start

Run this command from the project directory with Docker and Docker Compose installed.

```sh
docker compose up -d --build
```

Open [PyFleet](http://127.0.0.1:8080) and create the administrator account. The default configuration listens on the host’s loopback address. Registration closes after the first account is created.

The interface starts in English. Select **Español** on the sign-in screen or in the dashboard header. Each browser remembers its own preference. Changing languages reloads the page. Your programs’ console output stays in its original language.

- [Try the example bot](#first-service)
- [Run behind HTTPS with Caddy](#server-deployment)
- [Install on Proxmox VE with ProxMenux](PROXMENUX.md)
- [Set up automatic LXC notes and tags](PROXMENUX.md#automatic-notes-and-tags)

## First service

1. Select **New service → Folder** and choose [examples/bot](../examples/bot). You can also upload individual files or an unencrypted ZIP. The limit is 1,000 files and 100 MiB, both before and after extraction.
2. Provide a relative entry point if the project contains several scripts. PyFleet can detect a single script or a unique `main.py`.
3. Choose a Python version and profile. Add any arguments, environment variables, and secrets your script needs. Check **Start after creation** and select **Create service**.
4. In **Console**, send `ping`. The example replies with `pong`. Sending `hora` prints the time.

## Runtime profiles

The Docker image includes Python 3.14 and 3.12. A manual installation can find `python3.12` on PATH or use the path in `PYFLEET_PYTHON_312`.

| Profile | What it provides |
| --- | --- |
| Basic Python | A virtual environment and your requirements |
| Playwright + Chromium | Playwright and its matching Chromium build |
| Selenium + Chromium | Selenium with the system Chromium and ChromeDriver |
| FFmpeg | Access to `ffmpeg` and `ffprobe` |
| Custom | Additional Python packages selected from an administrator-defined list |

PyFleet starts the script in its directory and looks for the nearest `requirements.txt` there or in a parent directory within the project. A change to the requirements, profile, Python version, or selected packages triggers an environment rebuild on the next start. PyFleet does not run uploaded Dockerfiles.

For a browser test, upload [examples/playwright](../examples/playwright), choose Python 3.12 and **Playwright + Chromium**, and pass `--estado /data/state.json`. The first run downloads dependencies and Chromium. Run the example twice and open **Files → Persistent data** to check the run counter. The script exits after saving its state.

Arguments are parsed without a shell or variable expansion. Quote paths containing spaces. PyFleet maps `/data/file` and `--option=/data/file` in arguments to the service’s persistent directory. Inside Python, use `os.environ["PYFLEET_DATA_DIR"]`. PyFleet does not rewrite paths in source code.

Set `PYFLEET_PACKAGES=requests,httpx,pillow` to customize the package picker. This list does not restrict `requirements.txt`. To add OS libraries, build with `docker build --build-arg EXTRA_APT_PACKAGES="libpq5" -t pyfleet:local .`.

## Managing services

- **Console** streams stdout and stderr, keeps the latest 500 lines in memory, and reconnects automatically. **Pause output** freezes the view while the process continues. **Hide input** hides the command bar and the browser remembers this preference. **Send** writes a line to stdin for scripts that read it.
- **Metrics** show the main process’s CPU and resident memory every second. 100% CPU represents one core. Running means the process is alive, regardless of external connectivity.
- **Files** lets you create, edit, and delete UTF-8 source code up to 1 MiB. Images and data files such as JSON stay outside the editor. Restart after changing code.
- **Migration**. Stop the service, save changes, then open **Settings → Export encrypted service**. Enter the administrator password and choose a separate 12–256 character migration password. The `.pyfleet` file includes project files, persistent data, settings, variables and secrets. The limit is 100 MiB including metadata and 10,000 entries without links. The panel account, virtual environment, home directory and console logs are excluded.
- On the destination, select **New service → Restore .pyfleet** and enter the migration password. The restored service has a new ID and stays stopped. Its startup policy applies on the next panel restart. The destination must support the Python version and packages.
- **Settings** includes automatic startup and restart on failure. Both are off by default. Failed processes retry after 1, 2, 4, 8 seconds and so on up to 60 seconds. **Stop** cancels retries.

## Environment variables and secrets

Add multiple entries when creating a service or in **Settings**. Read variables with `os.environ["TOKEN"]`. Import one or more UTF-8 files under **Secrets** or type a value. Importing `token.txt` suggests the filename `token`, available at `/run/secrets/token`. File imports preserve line breaks. Each service supports up to 100 secrets, 64 KiB per file and 1 MiB total.

**Saved** means an encrypted value exists. **Empty** marks an empty variable. **Show** and **Hide** only affect text you are currently entering. Saved values are never sent back in settings. Leave a saved field blank to keep it, type a replacement, or select **Remove**. To replace a file, remove the old entry and import the replacement in the same save. Restart to apply changes.

PyFleet encrypts variables and secrets separately with AES-256-GCM before writing `service.json`. Uploaded files (including `.env` files), command arguments, and console output are outside this protection. Keep credentials out of all three.

### Isolation

Run only trusted programs and dependencies. Services share the kernel and network. The Linux broker starts the panel as UID 10001 and assigns a separate identity to each service. Dependency installation receives no secret files.

- **Docker** uses a private directory per process in `/dev/shm`. The path `/run/secrets` resolves through file descriptor 198. A child program that closes inherited descriptors must preserve it to use that path, for example `subprocess.run(command, pass_fds=(198,))`. Keep shared memory private, reserve `/run/secrets` for PyFleet, and avoid privileged mode and Docker socket mounts.
- **Native LXC** uses a private in-memory mount per process when running `broker.py` without `--docker`. The bot has read-only access to its secret files.
- **Direct Python execution** runs scripts with the panel user’s permissions and blocks services that require secret files.

## Server deployment

Point a domain at your server and make ports 80 and 443 available to Caddy. Copy `.env.example` to `.env` and set `PYFLEET_DOMAIN` to your hostname without a protocol or trailing slash. Restrict access to trusted clients until the first administrator is registered.

```sh
docker compose -f compose.server.yaml up -d --build
docker compose -f compose.server.yaml ps
docker compose -f compose.server.yaml logs --tail=80
```

Open your domain over HTTPS. [Caddy manages HTTPS](https://caddyserver.com/docs/automatic-https) and forwards WebSockets. Port 8080 stays inside the Compose network. To transfer an image between machines of the same architecture, run `python scripts/pack_image.py` on the build machine and `docker load -i pyfleet.tar` on the destination, then start Compose with `--no-build`.

## Accounts and backups

The single administrator can sign in from multiple devices. Sessions expire after eight hours. Signing out revokes the current session. Restarting the panel closes all sessions. The server limits login attempts and stores a salted scrypt verifier. Passwords require at least 15 characters in domain mode and 8 in local or LAN mode.

To recover access with the same Compose project and key volume, run the following commands. For local deployments, omit `-f compose.server.yaml`.

```sh
docker compose -f compose.server.yaml run --rm --no-deps --user 10001:10001 panel python security.py
docker compose -f compose.server.yaml restart panel
```

Changing the password preserves the encryption key. **Back up the `proyectos` and `claves` volumes separately** while the panel is stopped. Keep the key volume private. Without it, encrypted data cannot be recovered. Preserve the Compose project name, owners, groups, and permissions when moving data. Avoid `down -v`. Backups from before encryption was enabled may contain plaintext variables.

## Development and testing

Use Python 3.14 in a virtual environment. Run `python -m pip install -r requirements.txt`, then `python src/app.py`. Local projects and account data are stored in `data/` and `.vault/`. Open [PyFleet](http://127.0.0.1:8080) and follow the [first service walkthrough](#first-service) to check the console.

## License

PyFleet is licensed under the [GNU Affero General Public License, version 3](../LICENSE) (`AGPL-3.0-only`). If you modify PyFleet and let people interact with your modified version over a network, prominently offer them the corresponding source code free of charge as described in section 13.
