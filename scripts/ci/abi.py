"""Verify the actual shared objects instead of matching either filename."""
from pathlib import Path
import sys
from zipfile import ZipFile


def verify(path):
    root = {".aar": "jni", ".apk": "lib"}[Path(path).suffix]
    with ZipFile(path) as archive:
        for abi, machine in (("arm64-v8a", 183), ("x86_64", 62)):
            entry = f"{root}/{abi}/libpvn.so"
            if archive.namelist().count(entry) != 1:
                raise ValueError("Expected exactly one " + entry)
            with archive.open(entry) as obj:
                header = obj.read(20)
            if header[:6] != b"\x7fELF\x02\x01" or int.from_bytes(header[18:20], "little") != machine:
                raise ValueError("Wrong ELF machine: " + entry)
            print(f"{entry}: ELF64 {machine}")


def negative_checks(filename):
    from tempfile import TemporaryDirectory
    with TemporaryDirectory() as tmp, ZipFile(filename) as src:
        target = Path(tmp)/Path(filename).name
        entries = {name: src.read(name)[:64] for name in src.namelist() if name.endswith("/libpvn.so")}
        for name in entries:
            for action in ("remove", "swap"):
                with ZipFile(target, "w") as bad:
                    for key, data in entries.items():
                        if key == name and action == "remove":
                            continue
                        bad.writestr(key, next(v for k,v in entries.items() if k != key) if key == name else data)
                try:
                    verify(target)
                except ValueError as exc:
                    assert name in str(exc)
                    print("REJECT", action, name)
                else:
                    raise AssertionError(action + " " + name)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Supply AAR and APK")
    for filename in sys.argv[1:]:
        verify(filename)
        negative_checks(filename)
