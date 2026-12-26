"""Publish one qualified client bundle; never overwrite release/source history."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess


def digest(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def version_code(version: str) -> int:
    match = re.fullmatch(r"((?:0|[1-9][0-9]?)(?:\.(?:0|[1-9][0-9]?)){2})(?:-(dev|rc)\.([1-9][0-9]?))?", version)
    if not match:
        raise ValueError("Invalid shared client version")
    major, minor, patch = map(int, match[1].split("."))
    base = (major * 10000 + minor * 100 + patch) * 100
    if not base:
        raise ValueError("Invalid zero version")
    if not match[2]:
        return base
    slot = int(match[3])
    if match[2] == "rc":
        if base < 1000400 or slot > 9:
            raise ValueError("Invalid release candidate")
        slot += 90
    elif base >= 1000400 and slot > 90:
        raise ValueError("Slots 91..99 are reserved for Android release candidates")
    return base - 100 + slot


def required_assets(version: str) -> set[str]:
    android = {f"PersonalVPN-Android-{version}.apk", "ANDROID-SIGNATURE.txt"}
    if "-dev." in version:
        android.add(f"PersonalVPN-Android-ui-preview-{version}.zip")
    return android | {
        name for arch in ("x86", "x64") for name in (
            f"PersonalVPN-Setup-{version}-{arch}.exe",
            f"PersonalVPN-windows-{arch}-{version}.zip",
        )
    }


def verify_bundle(root: Path, version: str) -> list[dict]:
    required = required_assets(version)
    if not required <= {path.name for path in root.iterdir() if path.is_file()}:
        raise ValueError("A complete Android + Windows x86 + Windows x64 bundle is required")
    version_code(version)
    allowed = required | {f"PersonalVPN-ui-preview-{version}-{arch}.zip" for arch in ("x86", "x64")}
    sidecars = {f"SHA256SUMS-{arch}.txt" for arch in ("x86", "x64", "android")}
    for path in root.iterdir():
        if path.is_symlink() or not path.is_file() or path.name not in allowed | sidecars:
            raise ValueError("Unqualified or mixed-version asset: " + path.name)
    verified = set()
    for architecture in ("x86", "x64", "android"):
        checksum_file = root / f"SHA256SUMS-{architecture}.txt"
        for line in checksum_file.read_text(encoding="utf-8-sig").splitlines():
            expected, filename = line.split(maxsplit=1)
            filename = filename.removeprefix("./")
            if filename in verified or filename not in allowed or not re.fullmatch(r"[a-fA-F0-9]{64}", expected):
                raise ValueError("Unsafe or invalid platform checksum entry")
            owner = "android" if "Android-" in filename or filename == "ANDROID-SIGNATURE.txt" else ("x86" if "-x86" in filename else "x64")
            if architecture != owner:
                raise ValueError("Checksum on incorrect platform")
            path = root / filename
            if not path.is_file() or path.stat().st_size == 0 or digest(path) != expected.lower():
                raise ValueError(f"Platform checksum mismatch: {filename}")
            verified.add(filename)
    if not required <= verified:
        raise ValueError("Every installer must be covered by a platform checksum")
    if verified != {p.name for p in root.iterdir()} - sidecars:
        raise ValueError("Unqualified or mixed-version asset")
    return [{"name": name, "size": (root / name).stat().st_size, "sha256": digest(root / name)} for name in sorted(verified)]


def gh(*arguments: str, payload: dict | None = None) -> object:
    command = ["gh", *arguments]
    if payload is not None:
        command += ["--input", "-"]
    result = subprocess.run(command, input=json.dumps(payload) if payload is not None else None, text=True, capture_output=True, check=True)
    return json.loads(result.stdout) if result.stdout.strip() else None


def source_sha(repository: str, ref: str) -> str:
    item = gh("api", f"repos/{repository}/git/ref/{ref}")["object"]
    while item["type"] == "tag":
        item = gh("api", f"repos/{repository}/git/tags/{item['sha']}")["object"]
    if item["type"] != "commit":
        raise ValueError("Source ref must resolve to a commit")
    return item["sha"]


def preserve_branch(repository: str, branch: str, sha: str) -> None:
    try:
        existing = source_sha(repository, f"heads/{branch}")
    except subprocess.CalledProcessError as error:
        if "404" not in error.stderr:
            raise
        gh("api", "--method", "POST", f"repos/{repository}/git/refs", payload={"ref": f"refs/heads/{branch}", "sha": sha})
        print(f"Preserved {branch}: {sha}")
    else:
        if existing != sha:
            raise ValueError(f"Refusing to overwrite existing source branch {branch}")


def preserve_previous_clients(repository: str) -> None:
    for legacy in ("windows-v0.6.3", "android-v0.1.0"):
        preserve_branch(repository, f"legacy/{legacy}", source_sha(repository, f"tags/{legacy}"))
    releases = gh("release", "list", "--repo", repository, "--limit", "100", "--json", "tagName,isDraft,isPrerelease")
    for release in releases:
        tag = release["tagName"]
        if tag.startswith("client-v") and not release["isDraft"] and not release["isPrerelease"]:
            preserve_branch(repository, f"legacy/{tag}", source_sha(repository, f"tags/{tag}"))


def stage(root: Path, version: str, sha: str, source_branches: list[str]) -> None:
    """Stage only validated files. No credentials, network or Git refs required."""
    client = Path(__file__).resolve().parents[1]
    assets = verify_bundle(root, version)
    if not re.fullmatch("[0-9a-f]{40}", sha):
        raise ValueError("Expected exact source SHA")
    for platform in ("Android", "Windows"):
        shutil.copyfile(client / platform.lower() / "README.md", root / f"INSTALL-{platform}.md")
    manifest = {"schema": 1, "version": version, "sourceCommit": sha,
                "platforms": {"windows": ["x86", "x64"], "android": ["arm64-v8a", "x86_64"]},
                "sourceBranches": source_branches, "assets": assets}
    (root / "CLIENT-RELEASE.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    # Per-platform checksums were consumed above. Publish one unambiguous list.
    for path in root.glob("SHA256SUMS-*.txt"):
        path.unlink()
    lines = [f"{digest(path)}  {path.name}" for path in sorted(root.iterdir()) if path.is_file()]
    (root / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="ascii")


def release_notes(changelog: str, version: str) -> str:
    """Keep historical sections in Git, publish only the requested version."""
    sections = re.split(r"(?m)^##[ \t]+", changelog)
    pattern = re.compile(r"Client[ \t]+" + re.escape(version) + r"(?:[ \t]+·[^\n]*)?")
    selected = []
    for section in sections[1:]:
        title, _, body = section.partition("\n")
        if pattern.fullmatch(title.strip()):
            selected.append(body.strip())
    if len(selected) != 1 or not selected[0]:
        raise ValueError(f"Expected one nonempty release note for Client {version}")
    return selected[0]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--assets", type=Path, required=True)
    args = parser.parse_args()
    client = Path(__file__).resolve().parents[1]
    version = (client / "VERSION").read_text().strip()
    if not re.fullmatch(r"\d+\.\d+\.\d+(?:-dev\.[1-9][0-9]?)?", version):
        raise ValueError("Invalid shared client version")
    notes = release_notes((client / "RELEASE-NOTES.md").read_text(encoding="utf-8"), version)
    root = args.assets.resolve()
    verify_bundle(root, version)
    repository = os.environ["GITHUB_REPOSITORY"]
    sha = os.environ["GITHUB_SHA"]
    branch = os.environ["GITHUB_REF_NAME"]
    if branch == "reforge/v1-peregrine":
        raise ValueError("Peregrine CI is validation only")
    development = "-dev." in version
    if development and (os.environ.get("GITHUB_EVENT_NAME") != "workflow_dispatch" or branch != f"codex/client-v{version}"):
        raise ValueError("Development releases require dispatch from the matching development branch")
    if source_sha(repository, f"heads/{branch}") != sha:
        raise ValueError("A newer source commit exists; only the current qualified commit may publish")
    source_branches = [branch]
    if not development:
        preserve_previous_clients(repository)
        source_branches = [f"{prefix}/client-v{version}" for prefix in ("base", "release")]
        for source_branch in source_branches:
            preserve_branch(repository, source_branch, sha)
    stage(root, version, sha, source_branches)
    channel = ["--prerelease", "--latest=false"] if development else ["--latest"]
    subprocess.run(["gh", "release", "create", f"client-v{version}", "--repo", repository,
                    "--target", sha, *channel, "--title", f"Personal VPN Client {version}",
                    "--notes-file", "-", *map(str, sorted(root.iterdir()))], input=notes.encode("utf-8"), check=True)


if __name__ == "__main__":
    main()
