"""CI-only service override. The server and test CA exist only for this run."""
import sys
import subprocess
import time
sys.path.insert(0, "/usr/lib/personal-vpn")
from runtime import setup_routes, probe
if sys.argv[1] == "tun":
    setup_routes()
try:
    probe(sys.argv[1], "https://198.18.0.1:18445/ip", ["--cacert", "/run/pvn-proof/ca.crt"])
except Exception:
    via = ["--interface", "if!pvntun0", "--noproxy", "*"] if sys.argv[1]=="tun" else [
        "--proxy", "http://127.0.0.1:17890", "--noproxy", ""]
    subprocess.run(["/usr/bin/curl", "-q", "-vsS", "--max-time", "5", *via,
                    "--cacert", "/run/pvn-proof/ca.crt", "https://198.18.0.1:18445/ip"])
    raise
