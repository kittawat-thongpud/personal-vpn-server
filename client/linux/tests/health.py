"""CI-only service override. The server and test CA exist only for this run."""
import sys
sys.path.insert(0, "/usr/lib/personal-vpn")
from runtime import setup_routes, probe
if sys.argv[1] == "tun":
    setup_routes()
probe(sys.argv[1], "https://fixture.local:18445/ip",
      ["--connect-to", "fixture.local:18445:198.18.0.1:18445", "--cacert", "/run/pvn-proof/ca.crt"])
