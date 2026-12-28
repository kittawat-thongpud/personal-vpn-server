"""Determine jobs from the trusted event type, ref, version, commit marker and diff."""
import json
import os
from pathlib import Path
import re
import subprocess

BRANCH = "reforge/v1-peregrine"
ROLES = {
    "p1-baseline",
    "p1-spec-version",
    "p1-server-unit",
    "p1-server-integration",
    "p1-policy-import",
    "p1-release-policy",
    "p1-android-abi",
    "p2-core-unit",
    "p2-platform-unit",
    "p2-windows-runtime",
    "p2-android-runtime",
    "p2-leak-cancel",
    "p3-recovery-unit",
    "p3-failure-live",
    "p3-diagnostics",
    "p3-app-family",
    "p3-android-uid",
    "p4-token-surface",
    "p4-windows-ui",
    "p4-android-ui",
    "p4-click-cancel",
    "p4-upgrade-package",
    "p4-docs",
    "p4-stage",
}


def select(event, branch, version, subject, paths):
    if branch == "codex/smart-recovery-106" and event == "push" and version == "1.0.6":
        return ROLES.copy()
    if branch == "codex/production-105" and event == "push" and version == "1.0.5":
        return ROLES.copy()
    if branch != BRANCH or event not in ("push","pull_request","workflow_dispatch"):
        raise ValueError("Unexpected event or target ref")
    if (event == "workflow_dispatch" or re.fullmatch(r"1\.\d+\.\d+",version) or
            re.match(r"^reforge\(p[1-4]\): gate\b", subject, re.I)):
        return ROLES.copy()
    selected = {"p1-baseline"}
    for path in paths:
        if path.startswith(("spec/", "scripts/gen_spec", "VERSION", "client/VERSION", "client/Directory.")):
            selected.update(("p1-spec-version","p1-policy-import","p1-android-abi","p1-server-unit","p1-release-policy"))
        if path.startswith(("client/windows/", "client/android/", "spec/golden/")):
            selected.add("p1-policy-import")
        if path.startswith(("client/android/", "core/", "scripts/ci/abi", ".github/workflows/android")):
            selected.add("p1-android-abi")
        if path.startswith(("vpnctl", "tests/", "scripts/deployment", "Dockerfile", "compose.", "scripts/container",
                            "scripts/release_bundle", "scripts/vps_", "scripts/ci/firewall", "requirements")):
            selected.add("p1-server-unit")
            if not path.startswith("tests/test_"):
                selected.add("p1-server-integration")
        if path.startswith(("client/release/", ".github/workflows/", "scripts/ci/", "scripts/package")):
            selected.add("p1-release-policy")
        if path.startswith("docs/"):
            selected.add("p4-docs")
    # Scope development by platform. Full gates still require every role.
    phase = re.match(r"^reforge\(p([23])\)", subject)
    if phase and phase[1] == "2":
        for path in paths:
            if path.startswith(("spec/", "core/")):
                selected.update(role for role in ROLES if role.startswith("p2-"))
            if path.startswith("client/windows/"):
                selected.add("p2-platform-unit")
                if not path.startswith(("client/windows/guard-test/", "client/windows/app/PhysicalGuard.cs")):
                    selected.add("p2-windows-runtime")
            if path.startswith("client/android/"):
                selected.update(("p2-android-runtime", "p2-leak-cancel"))
    elif phase:
        if any(p.startswith(("core/", "client/windows/app/", "client/windows/guard-test/", "client/windows/build-tun-core.ps1", "client/windows/package.ps1")) for p in paths):
            selected.update(("p2-platform-unit","p2-windows-runtime"))
        if any(p.startswith(("core/", "client/android/app/src/main/", "client/android/app/src/androidTest/")) for p in paths):
            selected.update(("p2-android-runtime","p2-leak-cancel"))
        if any(p.startswith("core/") for p in paths):
            selected.add("p2-core-unit")
        for role in ROLES:
            if not role.startswith("p"+phase[1]+"-"):
                continue
            if any(path.startswith(("spec/","core/","client/")) and
                   not ("windows" in role and path.startswith("client/android/")) and
                   not ("android" in role and path.startswith("client/windows/")) for path in paths):
                selected.add(role)
    if subject.startswith("reforge(p4):"):
        if any(p.startswith(("client/windows/","scripts/ci/windows")) for p in paths):
            selected.update(("p2-platform-unit","p2-windows-runtime","p4-windows-ui"))
        if any(p.startswith(("client/android/","scripts/ci/android")) for p in paths):
            selected.update(("p2-android-runtime","p2-leak-cancel","p4-android-ui"))
        if "qualify snapshots" in subject:
            selected.update(("p1-server-unit","p1-server-integration"))
        if "qualify upgrade" in subject:
            selected.update(("p2-android-runtime","p2-leak-cancel","p4-upgrade-package"))
        if any(p.startswith(("spec/","scripts/ci/validate")) for p in paths):
            selected.add("p4-token-surface")
    if selected & {"p2-android-runtime","p2-leak-cancel","p3-android-uid","p4-android-ui","p4-click-cancel"}:
        selected.add("p1-android-abi")
    return selected


def verdict(jobs, sha):
    return (len(jobs) == len(ROLES) and {j["name"] for j in jobs} == ROLES and
            all(j["head_sha"] == sha and j["conclusion"] == "success" for j in jobs))


if __name__ == "__main__":
    def git(*args):
        return subprocess.check_output(["git",*args], text=True).strip()

    env = os.environ
    data = json.loads(Path(env["GITHUB_EVENT_PATH"]).read_text())
    before = data.get("pull_request",{}).get("base",{}).get("sha") or data.get("before")
    if not before or not before.strip("0"):
        before = "f536226ed9264ec9c32eedd220a06a830ee56898"
    files = git("diff","--no-renames","--name-only",before,"HEAD").splitlines()
    selected = select(env["GITHUB_EVENT_NAME"], env.get("GITHUB_BASE_REF") or env["GITHUB_REF_NAME"],
                      Path("VERSION").read_text().strip(),git("log","-1","--format=%s"), files)
    print("jobs",len(selected), sorted(selected))
    with open(env["GITHUB_OUTPUT"],"a") as f:
        print("jobs="+json.dumps(sorted(selected)),file=f)
