#!/usr/bin/env python3
"""Exercise actual scratch images, low ports, group permissions and ACME volume.

Requires a Linux Docker host and the two local images from compose.yaml.
Never uses existing deployment state, starts the production Compose project,
changes a firewall, or publishes ports on public interfaces.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tarfile
import tempfile
import time

import yaml

from release_bundle import build_bundle

ROOT = Path(__file__).resolve().parents[1]


def run(*command, **kwargs):
    return subprocess.run(command, check=True, text=True, capture_output=True, **kwargs).stdout


def main():
    if sys.platform != "linux" or os.geteuid() != 0:
        raise SystemExit("Run as root on a Linux Docker host.")
    with tempfile.TemporaryDirectory(prefix="vpn-container-smoke-") as temporary:
        work = Path(temporary)
        base = work / "extracted release"
        base.mkdir()
        archive = build_bundle("example/private-vpn", "v0.0.0",
                               {"xray": "sha256:" + "a" * 64, "hysteria": "sha256:" + "b" * 64}, work / "assets")
        with tarfile.open(archive) as bundle:
            bundle.extractall(base, filter="data")
        source = yaml.safe_load((ROOT / "compose.yaml").read_text())
        tagged = []
        def cli(*args, ok=True):
            # Run the EXTRACTED CLI from an unrelated cwd, without --root.
            result = subprocess.run([sys.executable, str(base / "vpnctl.py"), *args],
                                    cwd=work, capture_output=True, text=True)
            if ok and result.returncode:
                raise RuntimeError(result.stderr)
            if not ok:
                assert result.returncode, "Uninitialized/missing config unexpectedly accepted"
            return result
        missing = cli("check-deployment", ok=False)
        assert str(base / ".state/server.json") in missing.stderr
        cli("init", "--endpoint", "127.0.0.1", "--reality-target", "example.com:443",
            "--reality-sni", "example.com")
        cli("add-device", "smoke")
        document = yaml.safe_load((base / "compose.yaml").read_text())
        document["name"] = "vpn-ci-" + str(os.getpid())
        document.pop("x-runtime", None)
        for name, service in document["services"].items():
            service["restart"] = "no"
            service["ports"] = [f"127.0.0.1::{port.rsplit(':', 1)[-1]}" for port in service["ports"]]
            run("docker", "tag", source["services"][name]["image"], service["image"])
            if service["image"] not in tagged:
                tagged.append(service["image"])
        # Random host port on loopback only. Verify binding internal TCP443 as UID10001.
        document["services"]["xray"]["ports"] = ["127.0.0.1::443/tcp"]
        compose = base / "compose.yaml"
        compose.write_text(yaml.safe_dump(document, sort_keys=False))
        prefix = ("docker", "compose", "--project-directory", str(base), "-f", str(compose), "--profile", "hy2")
        try:
            # A missing host config must fail before a container is started.
            config = base / "runtime/xray/xray.json"
            original = config.read_bytes()
            config.unlink()
            missing = cli("start", ok=False)
            assert str(config) in missing.stderr
            assert not run(*prefix, "ps", "--all", "--quiet").strip()
            cli("render")
            assert config.read_bytes() == original
            print(cli("start").stdout, end="")
            for name in ("xray", "hysteria"):
                identifier = run(*prefix, "ps", "-q", name).strip()
                assert identifier, f"Missing {name} container"
                for _ in range(30):
                    record = json.loads(run("docker", "inspect", identifier))[0]
                    if record["State"]["Status"] == "running":
                        break
                    time.sleep(0.1)
                assert record["Config"]["User"] == ("10001:10001" if name=="xray" else "10002:10002")
                assert record["HostConfig"]["ReadonlyRootfs"]
                assert "ALL" in record["HostConfig"]["CapDrop"]
                bindings = record["HostConfig"]["PortBindings"]
                assert set(bindings) == ({"443/tcp"} if name == "xray" else {"443/udp"})
                other = "hysteria" if name == "xray" else "xray"
                helper = "alpine:3.22.2@sha256:4b7ce07002c69e8f3d704a9c5d6fd3053be500b7f1c69fc0d80990c2ad8dd412"
                run("docker", "run", "--rm", "--user", record["Config"]["User"], "--network", "none",
                    "--volumes-from", identifier, helper, "sh", "-ec",
                    f"cat /etc/vpn/{name}.json >/dev/null; ! cat /etc/vpn/{other}.json >/dev/null 2>&1 || exit 1; "
                    f"test ! -e /etc/vpn/{other}; ! touch /etc/vpn/.write || exit 1; " +
                    ("test ! -e /etc/vpn/tls.key" if name == "xray" else "cat /etc/vpn/tls.key >/dev/null"))
                print("PASS", name, record["Config"]["User"], "private RO mount", list(bindings))
                time.sleep(0.4)
                assert json.loads(run("docker", "inspect", identifier))[0]["State"]["Running"], name
                if name == "hysteria":
                    logs = subprocess.run(["docker", "logs", identifier], check=True,
                                          text=True, stdout=subprocess.PIPE,
                                          stderr=subprocess.STDOUT).stdout
                    assert "server up and running" in logs.lower(), "Hysteria didn't bind UDP443"
            address = run(*prefix, "port", "xray", "443").strip()
            with socket.create_connection(("127.0.0.1", int(address.rsplit(":", 1)[1])), timeout=5):
                pass
            # A successful low-port Hysteria start verified UID and config permissions.
            # Test the fresh ACME volume's ownership using a separate ephemeral helper.
            volume = next(m["Name"] for m in json.loads(run("docker", "inspect",
                run(*prefix, "ps", "-q", "hysteria").strip()))[0]["Mounts"] if m["Type"] == "volume")
            run("docker", "run", "--rm", "--user", "10002:10002", "--mount",
                f"type=volume,source={volume},target=/state",
                "alpine:3.22.2@sha256:4b7ce07002c69e8f3d704a9c5d6fd3053be500b7f1c69fc0d80990c2ad8dd412", "sh", "-c",
                "test -w /state && touch /state/.ci-write-check && rm /state/.ci-write-check")
            # Prove the real port publications without asking any external CA for a certificate.
            run(*prefix, "down")
            for profile, service in [("hy2-acme","hysteria-acme"), ("hy2","hysteria")]:
                selected = (*prefix[:-1], profile)
                run(*selected, "up", "-d", "--pull", "never", "--no-build", "--wait")
                assert set(run(*selected, "ps", "--services", "--status", "running").split()) == {"xray", service}
                ident = run(*selected, "ps", "-q", service).strip()
                ports = json.loads(run("docker", "inspect", ident))[0]["HostConfig"]["PortBindings"]
                assert set(ports) == ({"443/udp", "80/tcp"} if profile == "hy2-acme" else {"443/udp"})
                print("PASS", profile, "loopback bindings", list(ports))
                run(*selected, "down")
            print("PASS: extracted Release from another cwd, missing-file recovery, nonroot TCP/UDP443, RO config permissions, writable ACME volume")
        except BaseException:
            # No logs printed: core errors can contain generated identifiers.
            print("Container smoke test failed. Inspect the isolated CI containers before cleanup.", file=sys.stderr)
            raise
        finally:
            run(*prefix[:-1], "*", "down", "-v", "--remove-orphans")
            for tag in tagged:
                run("docker", "image", "rm", tag)


if __name__ == "__main__":
    main()
