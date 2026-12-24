"""Anchored Compose commands and mount checks. No credentials are printed."""
from __future__ import annotations

import json
from pathlib import Path
import shlex
import subprocess
from .peregrine_spec import COMPOSE_TIMEOUT_S, COMPOSE_START_S, XRAY_ID, HYSTERIA_ID


def identity(name):
    uid = XRAY_ID if name == "xray" else HYSTERIA_ID
    return f"{uid}:{uid}"


def active_names(root):
    state = root / ".state/server.json"
    mode = json.loads(state.read_text(encoding="utf8"))["settings"]["hy2_mode"] if state.is_file() else "pinned"
    return ("xray", "hysteria-acme" if mode == "acme" else "hysteria")


def service_path(root, name):
    path = root / "runtime" / name.removesuffix("-acme")
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("Runtime must not be a symbolic link")
    return path.resolve()


def command(root: Path, registry: bool = False) -> list[str]:
    root = root.resolve()
    compose = root / ("compose.registry.yaml" if registry else "compose.yaml")
    if not compose.is_file():
        raise ValueError(f"Missing {compose}. Extract the deployment bundle into this directory.")
    return ["docker", "compose", "--project-directory", str(root), "-f", str(compose), "--profile", "hy2-acme" if active_names(root)[1] == "hysteria-acme" else "hy2"]


def run(arguments: list[str], stage: str) -> str:
    try:
        result = subprocess.run(arguments, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=COMPOSE_TIMEOUT_S)
    except FileNotFoundError:
        raise ValueError("Docker was not found. Run scripts/install-docker-ubuntu.sh first.") from None
    except subprocess.TimeoutExpired:
        raise ValueError(f"{stage} timed out. Check Docker status and image availability on the VPS.") from None
    if result.returncode:
        # Core validation errors may contain configuration values: keep them local.
        raise ValueError(f"{stage} failed (exit {result.returncode}). Run on the VPS for details: {shlex.join(arguments)}")
    return result.stdout


def check_mounts(document: dict, root: Path) -> None:
    for name in active_names(root):
        expected = service_path(root, name)
        service = document.get("services", {}).get(name, {})
        if service.get("user") != identity(name):
            raise ValueError(f"{name}: expected container user {identity(name)}.")
        mounts = [mount for mount in service.get("volumes", []) if mount.get("type") == "bind"]
        if len(mounts) != 1 or mounts[0].get("target") != "/etc/vpn":
            raise ValueError(f"{name}: expected a bind mount from {expected} to /etc/vpn.")
        mount = mounts[0]
        if Path(mount.get("source", "")).resolve() != expected or not mount.get("read_only"):
            raise ValueError(f"{name}: /etc/vpn must mount {expected} read-only. Check the selected Compose file.")


def check(root: Path, registry: bool = False) -> list[str]:
    prefix = command(root, registry)
    document = json.loads(run(prefix + ["config", "--format", "json"], "Compose configuration check"))
    check_mounts(document, root)
    if registry:
        run(prefix + ["pull"], "Private GHCR image pull")
    else:
        for name in active_names(root):
            image = document["services"][name]["image"]
            run(["docker", "image", "inspect", image], f"Local {name} image check (load the release image archive first)")
    run(prefix + ["run", "--rm", "--no-deps", "--interactive=false", "--pull", "never", "xray",
                  "run", "-test", "-config", "/etc/vpn/xray.json"], "Xray container config/mount check")
    print(f"PASS: separate Compose mounts under {root.resolve() / 'runtime'} -> /etc/vpn (read-only).")
    print("PASS: Xray read and validated /etc/vpn/xray.json inside the container as UID 10001.")
    return prefix


def inspect_services(prefix: list[str], root: Path, *, required=True) -> dict[str, str]:
    starts = {}
    for name in active_names(root):
        identifier = run(prefix + ["ps", "--all", "--quiet", name], f"Find {name} container").strip()
        if not identifier:
            if required:
                raise ValueError(f"{name} container was not created.")
            continue
        record = json.loads(run(["docker", "inspect", identifier], f"Inspect {name} container"))[0]
        mounts = [item for item in record["Mounts"] if item["Type"] == "bind"]
        if (len(mounts) != 1 or mounts[0]["Destination"] != "/etc/vpn" or mounts[0]["RW"]
                or Path(mounts[0]["Source"]).resolve() != service_path(root, name)
                or record["Config"]["User"] != identity(name)):
            raise ValueError(f"{name}: unexpected running user or config mount")
        if record["State"]["Running"]:
            starts[name] = record["State"]["StartedAt"]
        elif required:
            raise ValueError(f"{name} exited. Inspect its local Compose logs.")
    return starts


def restart_active(root: Path, registry: bool = False) -> None:
    prefix = command(root, registry)
    # Inspect both profiles. A stale service from a mode switch must not escape revocation.
    all_services = prefix[:-1] + ["*"]
    running = set(run(all_services + ["ps", "--services", "--status", "running"], "Active services").split())
    if not running or not running.issubset(active_names(root)):
        raise ValueError("Cannot verify revocation: check active Compose services and TLS mode")
    before = inspect_services(prefix, root, required=False)
    if set(before) != running:
        raise ValueError("Active services changed before revoke. Retry --apply.")
    run(prefix + ["restart", *before], "Restart revoked device services")
    after = inspect_services(prefix, root, required=False)
    failed = [name for name, started in before.items() if after.get(name, "") <= started]
    if failed:
        raise ValueError("Revocation restart not verified: " + ", ".join(failed))
    print("Verified fresh container start times for " + ", ".join(before))


def start(root: Path, registry: bool = False) -> None:
    prefix = check(root, registry)
    run(prefix + ["up", "-d", "--no-build", "--pull", "never", "--force-recreate",
                  "--wait", "--wait-timeout", str(COMPOSE_START_S)], "Container startup")
    inspect_services(prefix, root)
    print("This checks local startup and mounts; test the tunnel from your client next.")
