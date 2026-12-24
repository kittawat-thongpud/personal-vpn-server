"""Hosted P2-11/15 preflight. Exercise real ALE filters and Windows DNS Client.
Only the runner's random .test namespace is sent to the local responder.
"""
import os
import ctypes
import math
import uuid
import json
from underlay import Sink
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
    seen = [t for n,t in observed[before:] if n == label.split(".")[0]]
    print(binary.name, label, result.stdout.strip().replace("\n"," / "), "resolver packets", seen, flush=True)
    return seen, result.stdout
def positive(label, binary=exe):
    seen, out = query(binary,label)
    if set(seen) != {1,28} or out.count("accepted") != 2 or out.count("answers=1") != 2:
        raise RuntimeError("Positive controls require working A/AAAA and TCP4/6")
session = str(uuid.uuid4())
service = int(sys.argv[4])
budget = int(sys.argv[5])
def command(verb):
    raw = subprocess.check_output([exe,"command",verb,session],text=True,timeout=8)
    state = json.loads(raw)
    if state["State"]=="ActionRequired" or state["Reason"]=="Request rejected":
        raise RuntimeError(state)
    return state

def wait_state(states, limit=20):
    deadline = time.monotonic()+limit
    previous = None
    while True:
        result = command("status")
        key = (result["State"], result["Generation"], result["Reason"])
        if key != previous:
            print("transition",key,"locks",result["Locks"],"core",result["CorePid"],flush=True)
            previous = key
        if result["State"] in states:
            print("service",result,flush=True)
            return result
        if time.monotonic()>deadline:
            raise RuntimeError(result)
        time.sleep(.1)

def core_pid():
    pid = int(subprocess.check_output(["powershell.exe","-NoProfile","-Command",
        "(Get-CimInstance Win32_Process -Filter \"Name='sing-box.exe' AND ParentProcessId="+str(service)+"\").ProcessId"],text=True).strip())
    print("service-owned core PID",pid, flush=True)
    return pid

echo = socket.create_server(("127.0.0.1",0))
def accept():
    while True:
        conn,_ = echo.accept()
        with conn:
            if conn.recv(1)==b"*":
                conn.sendall(b"+")
threading.Thread(target=accept,daemon=True).start()
def transfer():
    reply = subprocess.check_output([exe,"transfer","198.18.0.2",str(echo.getsockname()[1])],timeout=5,text=True)
    if reply.strip()!="receipt":
        raise RuntimeError("Missing policy_direct response")

def direct(label):
    subprocess.run([locked,"sink"],check=True,timeout=6)
    seen, out = query(locked,label)
    if "accepted" in out or out.count("AccessDenied") != 2:
        raise RuntimeError("P2-11 direct connections not denied on both families")
    if seen or "answers=1" in out:
        raise RuntimeError("P2-15 resolver reached outside Wintun")
    sink.check(False)

sink = Sink(root)
connected = False
try:
    positive("before",locked)
    subprocess.run([locked,"sink"],check=True,timeout=6)
    try:
        sink.check(True)
        control_failure = None
    except RuntimeError as err:
        # Collect independent DNS and service diagnostics in the same run.
        # Preserve the failed control as a hard failure at the end.
        print("FAILED physical control", err, flush=True)
        control_failure = err
        sink.seen.clear()
    guard_offset = len(observed)
    print("starting guarded TUN",flush=True)
    connected = True
    print(command("connect"),flush=True)
    initial = wait_state(["Verifying"])
    if initial["Locks"] != 1 or initial["Bypass"] != "policy_direct":
        raise RuntimeError("Missing effective guard or bypass")
    original = core_pid()
    direct("before")  # warm before activation, must have been flushed
    direct("miss")
    positive("control.via")
    cached, warm = query(locked,"control.via")
    if cached or warm.count("answers=1")!=2 or warm.count("AccessDenied")!=2:
        raise RuntimeError("Unexpected cached result or unlocked socket")
    transfer()
    start = time.perf_counter()
    subprocess.run(["taskkill.exe","/PID",str(original),"/F"],check=True)
    gap = wait_state(["Reconnecting"],limit=2)
    if gap["Locks"] != 1 or gap["CorePid"] != 0:
        raise RuntimeError("Expected a real supervised crash window under lock")
    def crash_probe():
        direct("crash")
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(1) as pool:
        during = pool.submit(crash_probe)
        restart = wait_state(["Verifying"],limit=budget/1000)
        transfer()
        elapsed = math.ceil((time.perf_counter()-start)*1000)
        print("policy_direct restored ms",elapsed,"budget",budget,flush=True)
        if elapsed > budget or restart["Generation"] <= initial["Generation"] or restart["Locks"] != 1 or restart["Bypass"] != "policy_direct" or core_pid()==original:
            raise RuntimeError("P2-12 recovery failed")
        during.result()
    direct("restart")
    print(command("cancel"),flush=True)
    paused = wait_state(["Paused"])
    if paused["Locks"]!=1 or paused["Generation"]!=restart["Generation"]:
        raise RuntimeError("Cancel released protection")
    direct("pause")
    transfer()
    positive("pausedcontrol.via")
    sink.check(False)
    if any(name in {"before","miss","crash","restart","pause"} for name,_ in observed[guard_offset:]):
        raise RuntimeError("Delayed brokered DNS query escaped during containment")
finally:
    if connected:
        command("disconnect")
        wait_state(["Disconnected"])
    sink.close()
positive("after",locked)
if control_failure is not None:
    raise control_failure
print("PASS service, scoped GetAddrInfo, TCP/UDP, core loss and explicit disconnect")
