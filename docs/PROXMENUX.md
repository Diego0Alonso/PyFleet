# PyFleet on Proxmox VE with ProxMenux

English · [Español](PROXMENUX.es.md) · [PyFleet](../README.md)

Run the OCI image in an application LXC with its own IP and two persistent volumes. This deployment does not require Docker inside the LXC. For Docker inside a Linux LXC, use the [Compose instructions](../README.md#quick-start). Both deployment types support automatic Proxmox notes.

## Automatic notes and tags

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

1. Edit [compose.proxmenux.yaml](../deploy/proxmox/compose.proxmenux.yaml) to set the HTTPS domain without a protocol. With a reverse proxy, preserve the Host header, forward WebSockets on `/ws`, and restrict the internal port to the proxy.
2. For direct LAN access instead, remove `PYFLEET_DOMAIN`, set `PYFLEET_LAN_IPS` to a comma-separated list of private IPv4 addresses, and place `lan.crt` and `lan.key` in `/vault`. The certificate must include the addresses in its SAN. UID 10001 needs read access. The panel accepts clients from the same /24 subnet over HTTPS on port 8080.
3. In **OCI manager Apps**, choose **Install an image that is not in the catalog** and paste the Compose configuration or load it from the node. Review the translated configuration before creating the LXC. See the [ProxMenux guide](https://proxmenux.com/en/docs/oci-manager/custom-image/).
4. Mount `/data` for projects, browsers and state, and `/vault` for the encryption key and account. Both must be writable by UID and GID 10001. Start with 2 vCPUs, 2 GiB RAM and enough disk space for browser downloads. Adjust for your workload. See [storage and networking](https://proxmenux.com/en/docs/oci-manager/storage-network/).
5. Restore both volumes before startup when migrating. For a fresh installation, open the domain or `https://LXC_IP:8080` from a trusted network and register the administrator. The first account closes registration.
6. Upload [examples/playwright](../examples/playwright), select **Playwright + Chromium** and Python 3.12, and use `--estado /data/state.json` as the arguments. Run twice and check **Files → Persistent data**. The process stops after saving its state.

The default image command requires private tmpfs storage at `/dev/shm`. For native isolation on an LXC supporting private mounts, run `/usr/bin/setpriv --no-new-privs /usr/local/bin/python -I /app/broker.py` without `--docker`. Verify compatibility on the target node and use trusted code and dependencies.
