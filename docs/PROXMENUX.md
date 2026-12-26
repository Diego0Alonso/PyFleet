# PyFleet on Proxmox VE with ProxMenux

English · [Español](PROXMENUX.es.md) · [PyFleet](../README.md)

Run the OCI image in an application LXC with its own IP and two persistent volumes. This deployment does not require Docker inside the LXC. For Docker inside a Linux LXC, use the [Compose instructions](../README.md#quick-start).

## Docker notes and optional tags

ProxMenux manages OCI notes. The PyFleet helper generates cards only for Docker and maintains tags in both modes.

Copy the project to the Proxmox node and run these commands as root from the project directory. Install once on each node that may run PyFleet, before or after deploying the panel.

```sh
python3 -I deploy/proxmox/proxmox_sync.py --dry-run
bash deploy/proxmox/install-proxmox-notes.sh
```

The installer uses the node’s Python 3 and Proxmox tools. It installs the program and templates in `/usr/local/lib/pyfleet-notes` and enables `pyfleet-notes.timer`. It does not put Proxmox credentials inside containers. Importing an image or Compose file alone does not install the timer.

Every two minutes, the node looks for the PyFleet broker and panel in running LXCs. It checks process namespaces to distinguish Docker from direct OCI deployments and waits for an IPv4 address on the interface configured as `net0`. Notes link to `https://IP:8080`. This assumes one PyFleet panel per LXC using the LAN configuration. If DHCP changes the address, the links update automatically. Certificates, published ports and allowed addresses must be updated separately. Reserve the LXC address in DHCP where possible.

PyFleet adds `pyfleet`, `python`, `lxc` and either `docker` or `oci`. Existing tags and text outside the `<!-- pyfleet:begin -->` and `<!-- pyfleet:end -->` markers are preserved. To exclude an LXC with a different domain, port or installation path, add the `pyfleet-ignore` tag. Rerun the installer after changing the templates.

```sh
# Synchronize now and inspect the result
systemctl start pyfleet-notes.service
journalctl -u pyfleet-notes.service -n 20 --no-pager
# Disable automation without removing existing notes
systemctl disable --now pyfleet-notes.timer
```

## PyFleet image

On Linux AMD64, use `ghcr.io/diego0alonso/pyfleet:latest` in OCI Manager. The template already includes this reference. No GHCR account is required. To pin a version, replace `latest` with the full commit SHA of a published build.

## Install with ProxMenux

1. Save [oci-compose.json](../deploy/proxmox/oci-compose.json) on the node. In **OCI manager Apps**, choose **Install an image that is not in the catalog**, then read an oci-compose from the host and enter the JSON path. The template uses HTTPS on port 8080, checks `/healthz` and requests 128 MiB of shared memory. Review the proposed storage (`local-zfs`), volume sizes and automatic startup before confirming. Alternatively, use the image reference option with `ghcr.io/diego0alonso/pyfleet:latest`.
2. Check that the preview includes persistent volumes at `/data` and `/vault`. Use an unprivileged LXC with 2 cores, 2 GiB RAM and a private IPv4 address on `eth0` via DHCP or static configuration. If your version omits the volumes or blocks the shared memory mount, import the [Compose file](../deploy/proxmox/compose.proxmenux.yaml) with `shm_size: 128m`.
3. Start the LXC. From a trusted device on the same /24, open **https://LXC_IP:8080** and register immediately. The first account becomes administrator. The self-signed certificate will trigger a browser warning. Verify the certificate fingerprint through a trusted channel before entering credentials.

### What happens at startup

PyFleet detects LXC, enables LAN HTTPS and reuses the tmpfs at `/dev/shm`. If missing, it attempts to mount tmpfs and stops if it cannot keep secrets in memory. PyFleet assigns only the two volume roots to UID and GID 10001. It waits up to 60 seconds for a private address, then stores a unique key and certificate in `/vault/auto-https`. No host script is needed for HTTPS. The notes and tags helper is optional.

Reserve the DHCP address. Restart the LXC after an IP change. At startup PyFleet issues a certificate for the detected address if needed and renews generated certificates with less than 30 days left. Restart at least once during that window. A complete `/vault/lan.crt` and `/vault/lan.key` pair overrides automatic certificates. Manage that pair yourself, including its IP SAN, validity and read permissions for UID 10001.

Restore both volumes before starting a migration. For a reverse proxy, remove `PYFLEET_LAN_IPS`, set `PYFLEET_DOMAIN` to the public hostname and forward Host and WebSockets on `/ws`. Restrict the HTTP backend to the proxy.

### Check the installation

Upload [examples/playwright](../examples/playwright), select **Playwright + Chromium** and Python 3.12, and use `--estado /data/state.json` as the arguments. Run twice and check that `runs` increases from 1 to 2 in **Console**. The process stops after saving its state.
