"""Run only in the disposable pinned CI checkout."""
from pathlib import Path
import subprocess
import sys

patch = [sys.executable, str(Path(__file__).with_name("patch.py"))]
subprocess.run([*patch, "--check"], check=True)
anchor = Path("common/tls/reality_client.go")
original = anchor.read_bytes()
try:
    anchor.write_bytes(original.replace(b"keyShareKeys.Ecdhe", b"changedAnchor"))
    if not subprocess.run([*patch,"--check"],capture_output=True).returncode:
        raise RuntimeError("Mutated anchor accepted")
finally:
    anchor.write_bytes(original)
subprocess.run(patch, check=True)
if not subprocess.run(patch,capture_output=True).returncode:
    raise RuntimeError("Patch applied twice")
print("PASS pinned revision, changed anchor and duplicate patch detection")
