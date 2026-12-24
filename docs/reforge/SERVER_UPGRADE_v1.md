# Server 0.1.1 → Peregrine 1.0.0

Operator procedure for an approved release. Do not deploy a dev build. Keep the provider console open. Schedule a maintenance window. Restarting the two services closes all existing connections, including other devices. Freeze provisioning until validation completes. Keep the existing images and state. Verify the release checksums and image digests against the trusted release manifest before extracting the bundle to a new directory. The examples assume a root shell and local images on amd64.

## Inventory and backup

```bash
set -eu
umask 077
cd /opt/personal-vpn
docker compose --profile hy2 ps
cat VERSION 2>/dev/null || cat release.json
docker compose --profile hy2 images -q | sort -u | xargs -r docker image inspect --format '{{.Id}} {{json .RepoDigests}}' > /root/personal-vpn-images-before.txt
docker compose --profile hy2 images -q | sort -u | xargs docker image save -o /root/personal-vpn-0.1.1-images.tar
.venv/bin/python vpnctl.py doctor
test ! -e /opt/personal-vpn-0.1.1
test -f /opt/peregrine-new/compose.yaml
test -f /opt/peregrine-new/scripts/peregrine_spec.py
docker compose --profile hy2 down
tar -czf /root/vpn-0.1.1-rollback.tgz .state runtime compose.yaml
mv /opt/personal-vpn /opt/personal-vpn-0.1.1
mv /opt/peregrine-new /opt/personal-vpn
cd /opt/personal-vpn
python3 -c 'import json; assert json.load(open("release.json"))["version"] == "v1.0.0"'
docker load -i /root/images-linux-amd64-v1.0.0.tar.gz
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
install -d -m 700 .state runtime
install -m 600 ../personal-vpn-0.1.1/.state/server.json .state/server.json
install -d -m 750 -o root -g 10001 runtime/xray
install -d -m 750 -o root -g 10002 runtime/hysteria
```

## Migrate without reinitializing

Pinned TLS only. Keep both files and the existing certificate fingerprint.

```bash
install -m 640 -o root -g 10002 ../personal-vpn-0.1.1/runtime/tls.{key,crt} runtime/hysteria/
```

For ACME instead, preserve the existing named volume. Confirm the project name and volume are correct with docker volume inspect before changing ownership. Use the same trusted, digest-pinned helper image on rollback. Do not use down -v.

```bash
docker volume inspect personal-vpn_hysteria-state
helper=alpine:3.22.2@sha256:4b7ce07002c69e8f3d704a9c5d6fd3053be500b7f1c69fc0d80990c2ad8dd412
docker run --rm --network none -v personal-vpn_hysteria-state:/state "$helper" chown -R 10002:10002 /state
```

If the previous endpoint is a hostname, obtain the actual numeric IP from the owner and use configure --endpoint with that IP. Preserve the previous TLS name via --hy2-domain when needed. A pin change requires reimport. Do not use DDNS, init or add-device. For IP profiles run the following from the new directory.

```bash
.venv/bin/python vpnctl.py render
.venv/bin/python vpnctl.py doctor
.venv/bin/python vpnctl.py check-deployment
.venv/bin/python vpnctl.py start
docker compose --profile '*' ps
stat -c '%u:%g %a %n' runtime/* runtime/*/*
```

Only xray and the selected Hysteria service should run. Check the two read-only mounts, GIDs 10001 and 10002 and 750/640 modes. Pinned uses profile hy2, ACME uses hy2-acme. TCP 80 must be absent for pinned. Check TCP and UDP 443 and authenticated HTTPS via both protocols with a controlled client. Validate identities and check the operator copy of the revocation list. For explicit revocation use `vpnctl.py revoke-device DEVICE --apply` with the venv and verify both fresh start times. Repeat --apply if restart verification fails. Registry deployments use --registry for check-deployment, start and --apply.

The optional scripts/vps_egress_firewall.nft is scoped to a dedicated bridge. Verify its real interface name using docker network inspect and ip link. Adjust the template on the operator copy if required. Check with nft -c -f before applying in a separate reviewed change. The host filter covers raw mapped IPv6. Go cores normalize mapped addresses and apply IPv4 destination restrictions. Never inject a mapped /96 into an IPv4-normalizing ACL because it may match ordinary IPv4 traffic.

## Roll back before reopening provisioning

If new revocations occurred, reconcile the current authoritative state in the old installation before restarting. Keep disabled devices disabled. Never blindly restore stale credentials. For ACME first stop the new services, then restore named-volume ownership to 10001:10001 using the same helper. The following assumes no credential changes during the freeze.

```bash
cd /opt/personal-vpn
docker compose --profile '*' down
test ! -e /opt/personal-vpn-failed
mv /opt/personal-vpn /opt/personal-vpn-failed
mv /opt/personal-vpn-0.1.1 /opt/personal-vpn
cd /opt/personal-vpn
# Reconcile only active -> revoked transitions. Refuse unknown devices or key changes.
.venv/bin/python - <<'PY'
import json, subprocess, sys
old = json.load(open(".state/server.json"))
current = json.load(open("../personal-vpn-failed/.state/server.json"))
assert old["reality_private_key"] == current["reality_private_key"]
assert old["devices"].keys() == current["devices"].keys()
for name, latest in current["devices"].items():
    prior = old["devices"][name]
    assert prior == dict(latest, active=prior["active"])
    assert prior["active"] or not latest["active"]
    if prior["active"] and not latest["active"]:
        subprocess.run([sys.executable,"vpnctl.py","revoke-device",name],check=True)
assert json.load(open(".state/server.json"))["devices"] == current["devices"]
PY
.venv/bin/python vpnctl.py render
.venv/bin/python vpnctl.py doctor
.venv/bin/python vpnctl.py start
docker compose --profile hy2 ps
```

Retest both protocols and denial for revoked devices. Keep backups outside the project with root-only permissions. If the optional table was installed for this migration, remove only that table after confirming its ownership with nft list table inet peregrine_egress.
