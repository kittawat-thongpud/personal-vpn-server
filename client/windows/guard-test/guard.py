"""Hosted P2-11/15 preflight. Exercise real ALE filters and Windows DNS Client.
Only the runner's random .test namespace is sent to the local responder.
"""
import os
import ctypes
from pathlib import Path
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time

if os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted" or sys.platform != "win32":
    raise SystemExit("Isolated Windows runner only")
zone = sys.argv[1]
root = Path(sys.argv[2]).resolve()
exe = root / "guard-test.exe"
locked = root / "locked.exe"
shutil.copyfile(exe, locked)
dns = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
dns.bind(("127.0.0.53", 53))
observed = []
dnscache_pid = int(sys.argv[3])

def report_sender(addr, label, qtype):
    # Query while the client is still waiting for the response. This trace
    # is evidence only. Never rely on a post-send PID lookup to enforce policy.
    size = ctypes.c_ulong()
    query = ctypes.windll.iphlpapi.GetExtendedUdpTable
    query(None, ctypes.byref(size), False, socket.AF_INET, 1, 0)
    size.value += 4096
    rows = ctypes.create_string_buffer(size.value)
    if query(rows, ctypes.byref(size), False, socket.AF_INET, 1, 0) != 0:
        print("UDP ownership unknown",flush=True)
        return
    senders = set()
    for i in range(struct.unpack_from("<I",rows)[0]):
        ip,port,pid = struct.unpack_from("<4sII",rows,4+i*12)
        if socket.ntohs(port & 0xffff) == addr[1] and socket.inet_ntoa(ip) in (addr[0],"0.0.0.0"):
            senders.add(pid)
    print("query",label,qtype,"UDP owner PIDs",sorted(senders),
          "Dnscache owner",senders=={dnscache_pid},flush=True)

def respond():
    while True:
        data, addr = dns.recvfrom(4096)
        p = 12
        labels = []
        while data[p]:
            labels.append(data[p+1:p+1+data[p]].decode("ascii").lower())
            p += data[p]+1
        qtype = int.from_bytes(data[p+1:p+3], "big")
        name = ".".join(labels)
        if not name.endswith(zone) or qtype not in (1,28):
            continue
        observed.append((name.split(".")[0],qtype))
        report_sender(addr, name.split(".")[0], qtype)
        ip = socket.inet_pton(socket.AF_INET,"192.0.2.66") if qtype==1 else socket.inet_pton(socket.AF_INET6,"2001:db8::66")
        dns.sendto(data[:2] + bytes.fromhex("81800001000100000000") + data[12:p+5]
                   + bytes.fromhex("c00c") + struct.pack("!HHIH", qtype, 1, 60, len(ip)) + ip, addr)
threading.Thread(target=respond, daemon=True).start()
listeners = [socket.create_server(("127.0.0.1",0)),socket.create_server(("::1",0),family=socket.AF_INET6)]
def query(binary,label):
    before = len(observed)
    result = subprocess.run([binary,label+zone+".",*(str(s.getsockname()[1]) for s in listeners)],
                            text=True, capture_output=True, timeout=35, check=True)
    time.sleep(.12)
    seen = [t for n,t in observed[before:] if n == label]
    print(binary.name, label, result.stdout.strip().replace("\n"," / "), "resolver packets", seen, flush=True)
    return seen, result.stdout
def positive(label, binary=exe):
    seen, out = query(binary,label)
    if set(seen) != {1,28} or out.count("accepted") != 2 or out.count("answers=1") != 2:
        raise RuntimeError("Positive controls require working A/AAAA and TCP4/6")
positive("before",locked)
with subprocess.Popen([exe,"guard",locked],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as p:
    try:
        ready = p.stdout.readline().strip()
        print(ready, flush=True)
        if ready != "ready filters=4":
            raise RuntimeError("Missing ALE filters")
        positive("control")
        cached, _ = query(locked,"control")
        seen, out = query(locked,"miss")
        positive("other")
    finally:
        if p.poll() is None:
            p.communicate(input="disconnect\n",timeout=5)
    if p.returncode:
        raise RuntimeError("Guard did not release normally")
positive("after",locked)
if "accepted" in out or out.count("AccessDenied") != 2:
    raise RuntimeError("P2-11 direct connections not denied on both families")
if seen or cached or "answers=1" in out:
    raise RuntimeError("P2-15 Dnscache egress without caller attribution. Keep previous TUN and refuse Proxy.")
print("PASS scoped GetAddrInfo and TCP tests")
