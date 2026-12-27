# Deploy Personal VPN · Peregrine 1.0.5

For 1.0.5 the Hysteria server image uses upstream 2.13.0 with a Linux UDP receive patch. Each forwarding socket requires 384 KiB effective receive memory. The standard listener uses 416 KiB. Check that the host permits at least 212992 bytes in net.core.rmem_max before switching images. No global sysctl change or added pacing is part of this release. A socket clamped below its target fails its buffer check. Keep the previous image and configuration together for rollback. Existing client profiles and the REALITY transport are unchanged.

Use this procedure for a **fresh** Linux amd64 installation during an approved deployment window. An existing installation needs [the migration and rollback runbook](docs/reforge/SERVER_UPGRADE_v1.md). Never run `init` over an existing server. CI qualification does not publish images or authorize deployment.

## Prepare a verified bundle

Obtain the approved `personal-vpn-v<version>.tar.gz`, matching linux/amd64 image archives and authenticated checksums for one build. Check the source revision, archive hashes and Xray/Hysteria digests against `release.json` and the trusted build record. Inspect the archive contents before extracting as root. Stop if the assets or provenance are missing. Commands below assume a root shell on a clean host with Docker Engine, Compose v2, Python 3 and venv. Set BUNDLE, XRAY_IMAGE and HY2_IMAGE to verified absolute paths.

```bash
set -eu
umask 077
test ! -e /opt/personal-vpn
mkdir /opt/personal-vpn
cd /opt/personal-vpn
tar -xzf "$BUNDLE"
docker load -i "$XRAY_IMAGE"
docker load -i "$HY2_IMAGE"
docker compose version
docker compose --profile '*' config --images
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Local image tags must match `compose.yaml` exactly. If an authenticated registry deployment was approved instead, use the digest-pinned `compose.registry.yaml` and pass `--registry` to check-deployment, start and revoke-device --apply. Authenticate with read-only access before pulling. Never put credentials in the bundle.

## Configure one device

Allow TCP 443 for REALITY and UDP 443 for Hysteria 2. Keep SSH management access restricted. Pinned TLS uses the `hy2` profile. For ACME use `--hy2-mode acme --hy2-domain NAME --acme-email EMAIL` with a valid DNS record and TCP 80 for `hy2-acme`. Both modes require the literal VPS IP. Select a reachable TLS 1.3 / HTTP/2 target and matching SNI. Set VPS_IP, TARGET_HOST and SERVER_NAME in the shell.

```bash
.venv/bin/python vpnctl.py init --endpoint "$VPS_IP" \
  --reality-target "$TARGET_HOST:443" --reality-sni "$SERVER_NAME" --hy2-mode pinned
.venv/bin/python vpnctl.py add-device laptop
.venv/bin/python vpnctl.py doctor
.venv/bin/python vpnctl.py check-deployment
.venv/bin/python vpnctl.py start
docker compose --profile '*' ps
```

Check read-only runtime mounts for Xray GID 10001 and Hysteria GID 10002. Keep directories 750 and files 640. For a missing mount, verify the working directory, group and mode. Restore authoritative state from an encrypted backup before `vpnctl.py render` if state is missing. Never initialize replacement keys for a mount failure. The local doctor and startup checks do not verify the Internet path. Import only the intended device's files from `exports/laptop/` (xray.json, hysteria.json, links.txt) over a secure channel. Verify authenticated HTTPS and expected exit address from a controlled client for each protocol.

## Operate and recover

Use the same venv for all management commands. `vpnctl.py list-devices` checks membership and `vpnctl.py export laptop` refreshes that device's export. Use a unique name for every device. After add-device, configure or render, run doctor, check-deployment and start during a maintenance window. Start recreates containers and interrupts sessions. After `vpnctl.py rotate-certificate` for pinned TLS, redistribute the new pin before reconnecting.

To revoke, run `.venv/bin/python vpnctl.py revoke-device laptop --apply`, check both fresh start times and confirm that the revoked credentials fail. Repeat --apply if verification fails. Preserve current revocations when rolling back. Protect backups of state, runtime, image digests and ACME volume data. Never share raw exports, secrets or server state in an issue.
