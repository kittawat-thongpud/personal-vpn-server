"""Only the URL and test trust anchor differ on the disposable CI network."""
import sys
sys.path.insert(0, "/usr/lib/personal-vpn")
from runtime import supervise
supervise(sys.argv[1], "https://198.18.0.1:18445/ip", ["--cacert", "/run/pvn-proof/ca.crt"])
