"""Verify the exact, qualified outputs of one Actions attempt. No release API."""
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
import tarfile
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "client" / "release"))
sys.path.insert(0, str(ROOT / "scripts"))
from publish import stage, digest, required_assets


def expect(condition, reason):
    if not condition:
        raise ValueError(reason)


def snapshot(version, sha):
    """Convert the two local images to OCI, verify each blob and bind the bundle."""
    from release_bundle import build_bundle, FILES
    import yaml
    digests = {}
    compose = yaml.safe_load((ROOT / "compose.yaml").read_text())
    for name in ("xray", "hysteria"):
        ref = compose["services"][name]["image"]
        dst = Path(os.environ["RUNNER_TEMP"]) / (name + "-oci")
        subprocess.run(["skopeo", "copy", "docker-daemon:" + ref, "oci:" + str(dst) + ":candidate"], check=True)
        def verify(desc):
            algo, value = desc["digest"].split(":")
            blob = dst / "blobs" / algo / value
            expect(algo == "sha256" and digest(blob) == value and blob.stat().st_size == desc["size"], "Invalid OCI blob")
            return blob
        desc, = json.loads((dst / "index.json").read_bytes())["manifests"]
        image = json.loads(verify(desc).read_bytes())
        for layer in image["layers"]:
            verify(layer)
        inspect = json.loads(subprocess.check_output(["docker", "inspect", "--type", "image", ref]))[0]
        config = json.loads(verify(image["config"]).read_bytes())
        expect(config["rootfs"]["diff_ids"] == inspect["RootFS"]["Layers"], "Wrong image content")
        expect((config["os"],config["architecture"]) == ("linux","amd64"), "Bad server architecture")
        digests[name] = desc["digest"]
    bundle = build_bundle(os.environ["GITHUB_REPOSITORY"], "v" + version, digests, Path("server-stage"))
    with tarfile.open(bundle) as archive:
        expect(set(archive.getnames()) == set(FILES) | {"release.json", "compose.yaml", "compose.registry.yaml"}, "Bad deployment files")
        expect(all(m.isfile() for m in archive.getmembers()), "Not a regular file")
        meta = json.load(archive.extractfile("release.json"))
        expect(meta["images"] == digests and meta["version"] == "v"+version, "Bad server manifest")
        registry = yaml.safe_load(archive.extractfile("compose.registry.yaml"))
        for name, value in digests.items():
            expect(registry["services"][name]["image"].endswith("@"+value), "Unpinned server image")
    record = dict(schema=1, version=version, sourceCommit=sha, oci=digests, bundle=bundle.name, sha256=digest(bundle))
    (bundle.parent / "server.json").write_text(json.dumps(record, indent=2)+"\n")
    print(record)


def check(version,sha):
    server = json.loads(Path("server-stage/server.json").read_text())
    expect((server["schema"],server["version"],server["sourceCommit"]) == (1,version,sha), "Mixed server identity")
    bundle = Path("server-stage") / ("personal-vpn-v"+version+".tar.gz")
    expect(bundle.name == server["bundle"] and digest(bundle)==server["sha256"], "Bundle hash mismatch")
    out = Path("client-stage")
    out.mkdir()
    for base in ("stage-x64","stage-x86","android-stage"):
        for item in Path(base).iterdir():
            expect(item.is_file() and not item.is_symlink() and not (out/item.name).exists(), "Unexpected signing inputs")
            shutil.copyfile(item,out/item.name)
    if "-dev." in version:
        preview = out / f"PersonalVPN-Android-ui-preview-{version}.zip"
        images = sorted(Path("device").rglob("*.png"))
        expect(images, "Missing emulator evidence")
        with zipfile.ZipFile(preview,"w") as dst:
            for image in images:
                expect(image.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"), "Invalid emulator preview")
                dst.write(image,image.relative_to("device"))
        with (out/"SHA256SUMS-android.txt").open("a") as sums:
            sums.write(f"{digest(preview)}  {preview.name}\n")
    for arch in ("x64","x86"):
        with zipfile.ZipFile(out / f"PersonalVPN-windows-{arch}-{version}.zip") as package:
            names = {n.replace("\\","/") for n in package.namelist()}
            expect({"PersonalVPN.exe","PersonalVPN.dll","cores/sing-box.exe","cores/wintun.dll","Assets/personal-vpn.ico"} <= names, "Incomplete desktop")
            expect(package.testzip() is None and not any(n.lower().endswith((".pdb",".key",".pfx",".log",".jks",".keystore")) or "guard-test" in n.lower() or ".." in Path(n).parts for n in names), "Invalid installer input")
            expect(package.read("CLIENT-VERSION.txt").decode("utf-8-sig").strip()==version, "Client package drift")
    stage(out, version, sha, [os.environ["GITHUB_REF_NAME"]])
    manifest = json.loads((out/"CLIENT-RELEASE.json").read_text())
    expect((manifest["schema"],manifest["version"],manifest["sourceCommit"]) == (1,version,sha), "Mixed client identity")
    expect({x["name"] for x in manifest["assets"]} == required_assets(version), "Incorrect inventory")
    subprocess.run(["sha256sum","-c","SHA256SUMS.txt"],cwd=out,check=True)
    audit = Path("qualified")
    audit.mkdir()
    for file in (out/"CLIENT-RELEASE.json",out/"SHA256SUMS.txt",Path("server-stage/server.json")):
        shutil.copyfile(file,audit/file.name)


if __name__ == "__main__":
    version=(ROOT/"VERSION").read_text().strip()
    sha=os.environ["GITHUB_SHA"]
    expect((ROOT/"client/VERSION").read_text().strip()==version and subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()==sha,"Wrong checkout")
    expect(os.environ["GITHUB_EVENT_NAME"]=="push" and (
        os.environ["GITHUB_REF_NAME"]=="reforge/v1-peregrine" or
        (os.environ["GITHUB_REF_NAME"]=="codex/smart-recovery-106" and version=="1.0.6") or
        (os.environ["GITHUB_REF_NAME"]=="codex/production-105" and version=="1.0.5")
    ),"Untrusted staging run")
    {"snapshot":snapshot,"check":check}[sys.argv[1]](version,sha)
