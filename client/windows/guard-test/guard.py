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
import select
import queue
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
tighten = root / "tighten.exe"
blocked = root / "denied.exe"
for fixture in (tighten,blocked):
    shutil.copyfile(exe, fixture)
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
# Read SCM directly. No PowerShell startup time in the crash window.
advapi = ctypes.WinDLL("advapi32", use_last_error=True)
pointer = ctypes.c_void_p
advapi.OpenSCManagerW.restype = advapi.OpenServiceW.restype = pointer
advapi.OpenServiceW.argtypes = (pointer,ctypes.c_wchar_p,ctypes.c_uint32)
advapi.QueryServiceStatusEx.argtypes = (pointer,ctypes.c_int,pointer,ctypes.c_uint32,pointer)
manager = advapi.OpenSCManagerW(None,None,1)
handle = advapi.OpenServiceW(manager,"PersonalVpnService",4)
if not handle:
    raise ctypes.WinError(ctypes.get_last_error())

def scm():
    fields = (ctypes.c_uint32*9)()
    needed = ctypes.c_uint32()
    if not advapi.QueryServiceStatusEx(handle,0,fields,ctypes.sizeof(fields),ctypes.byref(needed)):
        raise ctypes.WinError(ctypes.get_last_error())
    # state, accepted, exit, checkpoint, hint, pid
    return tuple(fields[i] for i in (1,2,3,5,6,7))

def inventory(want):
    count = int(subprocess.check_output([exe,"inventory"],text=True,timeout=4))
    print("runtime provider filters",count,flush=True)
    if count != want:
        raise RuntimeError("Unexpected static BFE inventory")

def require_idle():
    for sample in range(3):
        actual=scm()
        print("post-disconnect SCM state, accepted, exit, checkpoint, hint, PID",actual,flush=True)
        if actual != (4,5,0,0,0,service):
            raise RuntimeError("Disconnect must return the same SCM process to running idle")
        time.sleep(.35)
    inventory(0)

def command(verb):
    raw = subprocess.check_output([exe,"command",verb,session],text=True,timeout=8)
    state = json.loads(raw)
    if verb=="rollback":
        if state["Reason"]!="Request rejected" or state.get("RequiresDisconnect") is not True:
            raise RuntimeError("Service permitted a downgrade before Disconnect")
        return state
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
def serve_echo(conn, response=b"+"):
    with conn:
        conn.settimeout(5)
        while conn.recv(1)==b"*":
            conn.sendall(response)

def accept(listener=echo,response=b"+"):
    while True:
        conn,_ = listener.accept()
        threading.Thread(target=serve_echo,args=(conn,response),daemon=True).start()
threading.Thread(target=accept,daemon=True).start()


class PlannedFlow:
    """Track a single policy_direct socket from before Cancel until after Retry."""
    def __enter__(self):
        self.client = subprocess.Popen([exe,"stream","198.18.0.2",str(echo.getsockname()[1])],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
        self.samples = []
        def observe():
            for line in self.client.stdout:
                self.samples.append((int(line),time.perf_counter()))
        self.observer = threading.Thread(target=observe, daemon=True)
        self.observer.start()
        try:
            self.require_progress("before")
        except BaseException:
            self.client.kill()
            self.client.wait(timeout=3)
            raise
        return self

    def require_progress(self,stage):
        start=len(self.samples)
        limit=time.perf_counter()+2
        while len(self.samples) < start+2:
            if self.client.poll() is not None or time.perf_counter()>=limit:
                raise RuntimeError(f"policy_direct stream interrupted at {stage}")
            time.sleep(.01)
        print(f"policy_direct stream {stage} receipts={len(self.samples)}",flush=True)

    def __exit__(self,error,*_):
        try:
            if self.client.poll() is None:
                self.client.stdin.write("finish\n")
                self.client.stdin.flush()
            result=self.client.wait(timeout=4)
            self.observer.join(timeout=1)
            if error is None:
                if result or self.observer.is_alive() or not self.samples:
                    raise RuntimeError("policy_direct stream aborted")
                numbers,times=zip(*self.samples)
                gap=max(b-a for a,b in zip(times,times[1:]))
                print(f"policy_direct one socket receipts={len(times)} max_gap_ms={gap*1000:.1f}",flush=True)
                if numbers!=tuple(range(1,len(times)+1)) or gap>=2:
                    raise RuntimeError("policy_direct receipt continuity failed")
        finally:
            if self.client.poll() is None:
                self.client.kill()
                self.client.wait(timeout=3)


def transfer():
    reply = subprocess.check_output([exe,"transfer","198.18.0.2",str(echo.getsockname()[1])],timeout=5,text=True)
    if reply.strip()!="receipt":
        raise RuntimeError("Missing policy_direct response")

def benchmark(mode):
    subprocess.run([exe,"sample",mode,str(echo.getsockname()[1])],timeout=35,check=True)


def denied():
    result=subprocess.check_output([blocked,"must-reject",str(echo.getsockname()[1])],text=True,timeout=6)
    if not result.startswith("denied "):
        raise RuntimeError("App Block did not deny test flow")
    print("App Block",result.strip(),flush=True)


def direct(label):
    subprocess.run([locked,"sink"],check=True,timeout=6)
    seen, out = query(locked,label)
    if "accepted" in out or out.count("AccessDenied") != 2:
        raise RuntimeError("P2-11 direct connections not denied on both families")
    if seen or "answers=1" in out:
        raise RuntimeError("P2-15 resolver reached outside Wintun")
    sink.check(False)

def hard_kill(previous, expected="Verifying"):
    global service
    expected_locks=2 if expected=="Paused" else 1
    expected_inventory=12+8*expected_locks
    inventory(expected_inventory)
    old=service
    if scm()[5]!=old:
        raise RuntimeError("SCM owner changed before hard kill")
    start=time.perf_counter()
    subprocess.run(["taskkill.exe","/PID",str(old),"/F"],check=True,timeout=5)
    while scm()[0]!=1 and time.perf_counter()-start<1:
        time.sleep(.01)
    print("SCM after force kill",scm(),flush=True)
    if scm()[0]!=1:
        raise RuntimeError("No confirmed service downtime")
    # Exercise both IP families and GetAddrInfoW in parallel. The first two
    # lines from Winsock can precede the 12s+ resolver timeout by design.
    label="servicecrash" if expected=="Verifying" else "pausedcrash"
    with subprocess.Popen([locked,label+zone+".",*(str(s.getsockname()[1]) for s in listeners)],
                          stdout=subprocess.PIPE,text=True) as caller:
        with ThreadPoolExecutor(3) as pool:
            packets=pool.submit(subprocess.run,[locked,"sink"],check=True,timeout=6)
            filters=pool.submit(inventory,expected_inventory)
            def read_starts():
                lines=[]
                while sum(line.startswith("issuing GetAddrInfoW ") for line in lines)<2:
                    line=caller.stdout.readline()
                    if not line:
                        raise RuntimeError(lines)
                    lines.append(line)
                return "".join(lines)
            outgoing=pool.submit(read_starts)
            held_flows.send(4 if expected=="Verifying" else 6)
            begin=outgoing.result(timeout=4)
            packets.result()
            filters.result()
            gap=scm()
            print("both lookups started, TCP+UDP sent during confirmed gap",gap,begin.strip(),flush=True)
            if gap[0]!=1 or "AccessDenied" not in begin or begin.count("AccessDenied")!=2:
                raise RuntimeError("Missing sustained SCM crash interval or ALE denial")
            deadline=start+budget/1000
            while time.perf_counter()<deadline:
                status=scm()
                if status[0]==4 and status[5] not in (0,old):
                    service=status[5]
                    break
                time.sleep(.03)
            if service==old:
                raise RuntimeError("SCM did not auto-restart the service")
            print("SCM replacement",scm(),"observed ms",math.ceil((time.perf_counter()-start)*1000),flush=True)
            while time.perf_counter()<deadline:
                try:
                    new=command("status")
                except subprocess.CalledProcessError:
                    # RUNNING can precede Wintun and named pipe readiness.
                    continue
                if new["State"]==expected:
                    break
                time.sleep(.05)
            else:
                raise RuntimeError("No reconciled session before deadline")
            if (new["Session"]!=session or new["Generation"]<=previous["Generation"] or
                new["CorePid"] in (0,previous["CorePid"]) or new["Locks"]!=expected_locks or new["Bypass"]!="policy_direct"):
                raise RuntimeError(new)
            transfer()
            elapsed=math.ceil((time.perf_counter()-start)*1000)
            print("service crash policy_direct restored ms",elapsed,"budget",budget,new,flush=True)
            if elapsed>budget or core_pid()!=new["CorePid"]:
                raise RuntimeError("Service recovery failed")
            inventory(expected_inventory)
            tail=caller.communicate(timeout=35)[0]
            print("hard-kill resolver result",tail.strip(),flush=True)
            if caller.returncode or "answers=1" in begin+tail or (begin+tail).count("GetAddrInfo ")!=2:
                raise RuntimeError("Invalid SCM outage DNS result")
    if any(name==label for name,_ in observed):
        raise RuntimeError("DNS leak on SCM termination")
    held_flows.denied()
    return new

class RetainedFlows:
    def __init__(self):
        self.peers=[]
        self.responses=queue.Queue()
        self.proc=None

    def start(self):
        controls=[socket.create_server(("127.0.0.1",0)),socket.create_server(("::1",0),family=socket.AF_INET6)]
        try:
            self.proc=subprocess.Popen([locked,"keep",*(str(s.getsockname()[1]) for s in controls)],
                                       stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
            for listener in controls:
                listener.settimeout(5)
                peer,_=listener.accept()
                self.peers.append(peer)
            def collect():
                for answer in self.proc.stdout:
                    self.responses.put(answer.strip())
            threading.Thread(target=collect,daemon=True).start()
            self.send(1)
            for peer in self.peers:
                peer.settimeout(2)
                if peer.recv(1)!=b"\x01":
                    raise RuntimeError("Warm TCP payload missing")
            time.sleep(.25)
            if not {(4,17,6551),(6,17,6551)}.issubset(sink.seen):
                raise RuntimeError("Warm connected UDP missing")
        finally:
            for listener in controls:
                listener.close()

    def send(self,marker):
        self.proc.stdin.write(str(marker)+"\n")
        self.proc.stdin.flush()
        status=self.responses.get(timeout=3)
        print("existing TCP4 UDP4 TCP6 UDP6",marker,status,flush=True)
        if len(status.split())!=4 or (marker==1 and status.split()!=["sent"]*4):
            raise RuntimeError("Warm socket fixture failure")

    def denied(self):
        if self.proc.poll() is not None:
            raise RuntimeError("Existing handle fixture died")
        # A reset is a valid denial. No TCP payload may reach either peer.
        if self.peers:
            for peer in select.select(self.peers,[],[],.15)[0]:
                try:
                    if peer.recv(4096):
                        raise RuntimeError("Pre-existing TCP stream carried protected bytes: "+str(peer.family))
                except ConnectionResetError:
                    pass
                self.peers.remove(peer)
                peer.close()
        sink.check(False)

    def close(self):
        if self.proc is not None:
            self.proc.stdin.close()
            if self.proc.wait(timeout=4):
                raise RuntimeError("Existing connection probe failed")
        for peer in self.peers:
            peer.close()

held_flows=RetainedFlows()
sink = Sink(root)
connected = False
try:
    subprocess.run([exe,"paths"],check=True,timeout=10)
    benchmark("baseline")
    positive("before",locked)
    held_flows.start()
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
    subprocess.run([tighten,"sink"],check=True,timeout=6)
    sink.check(True)
    guard_offset = len(observed)
    def lease(mode):
        subprocess.run([exe, "lease", mode, os.environ["PVN_NIC_INDEX"]], timeout=10, check=True)
    lease("1")
    print("starting guarded TUN",flush=True)
    connected = True
    print(command("connect"),flush=True)
    initial = wait_state(["Verifying"])
    lease("acquired")
    if initial["Locks"] != 1 or initial["Bypass"] != "policy_direct":
        raise RuntimeError("Missing effective guard or bypass")
    held_flows.send(2)
    held_flows.denied()
    denied()
    benchmark("policy_direct")
    original = core_pid()
    subprocess.run(["powershell.exe","-NoProfile","-Command",
        "$ids=@("+str(original)+","+str(service)+"); "
        "$ErrorActionPreference='Stop'; "
        "if (Get-NetTCPConnection -State Listen | Where-Object { $_.OwningProcess -in $ids })"
        " { throw 'TUN must not expose a TCP listener' }"],check=True,timeout=15)
    subprocess.run([exe,"paths"],check=True,timeout=10)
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
    held_flows.send(3)
    held_flows.denied()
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
    denied()
    restart=hard_kill(restart)
    lease("acquired")
    direct("recovered")
    positive("servicecontrol.via")
    with PlannedFlow() as flow:
        cancelled=time.perf_counter()
        print(command("cancel"),flush=True)
        paused = wait_state(["Paused"])
        duration=(time.perf_counter()-cancelled)*1000
        print("acknowledged pause ms",duration,flush=True)
        if duration>=int(sys.argv[6]):
            raise RuntimeError("Cancel missed its deadline")
        if paused["Locks"]!=1 or paused["Generation"]!=restart["Generation"]:
            raise RuntimeError("Cancel released protection")
        held_flows.send(5)
        flow.require_progress("paused")
        direct("pause")
        held_flows.denied()
        transfer()
        positive("pausedcontrol.via")
        flow.require_progress("paused-under-load")
        command("retry")
        resumed=wait_state(["Verifying"])
        if resumed["CorePid"]!=paused["CorePid"] or resumed["Generation"]!=paused["Generation"] or resumed["Locks"]!=1:
            raise RuntimeError("Retry lost its protected generation")
        transfer()
        flow.require_progress("retry")
        command("cancel")
        held=wait_state(["Paused"])
        flow.require_progress("paused-again")
        denied()
        strengthened=command("strengthen")
        if strengthened["Locks"]!=2 or strengthened["State"]!="Paused" or strengthened["CorePid"]!=held["CorePid"]:
            raise RuntimeError("In-place TunnelOnly upgrade failed")
        inventory(28)
        subprocess.run([tighten,"sink"],check=True,timeout=6)
        sink.check(False)
        flow.require_progress("strengthened")
        rejected=command("rollback")
        if rejected["Locks"]!=2 or rejected["State"]!="Paused":
            raise RuntimeError("Refused downgrade changed policy")
        inventory(28)
        flow.require_progress("downgrade-refused")
    hard_kill(strengthened,"Paused")
    lease("acquired")
    subprocess.run([tighten,"sink"],check=True,timeout=6)
    sink.check(False)
    denied()
    transfer()
    held_flows.denied()
    if any(name in {"before","miss","crash","restart","servicecrash","pausedcrash","recovered","pause"} for name,_ in observed[guard_offset:]):
        raise RuntimeError("Delayed brokered DNS query escaped during containment")
    command("disconnect")
    wait_state(["Disconnected"])
    require_idle()
    lease("restored")
    lease(os.environ["PVN_OLD_FORWARD"])
    session = str(uuid.uuid4())
    family_port=echo.getsockname()[1]
    secondary_echo=socket.create_server(("127.0.0.2", family_port))
    threading.Thread(target=accept,args=(secondary_echo,b","),daemon=True).start()
    for action in ("Tunnel","TunnelOnly","Block","Bypass"):
        directory=root/action
        directory.mkdir()
        for source in root.iterdir():
            if source.is_file() and source.suffix in (".dll",".json"):
                shutil.copyfile(source,directory/source.name)
        for name in ("parent.exe","helper.exe"):
            shutil.copyfile(exe,directory/name)

    def family(action, *args, image="helper.exe"):
        folder=root/action
        result=subprocess.run([folder/"parent.exe","launch",folder/image,*args],
                              text=True,timeout=10,check=True,stdout=subprocess.PIPE)
        print("parent",action,"child",image,"mode",args[0],result.stdout.strip(),flush=True)
        return result.stdout.strip()
    family("TunnelOnly","sink")
    sink.check(True)
    subprocess.run([root/"first_socket.exe"],check=True,timeout=6)
    sink.check(True)
    command("families")
    admission=wait_state(["Verifying"])
    if admission["Locks"]!=2:
        raise RuntimeError("Pre-admission did not lock both images")
    inventory(36)  # 12 DNS, 16 exact, 8 pre-armed folder filters
    family("TunnelOnly","sink")
    sink.check(False)
    for action in ("Tunnel","TunnelOnly","Bypass"):
        if family(action,"transfer" if action=="Bypass" else "via-tunnel","198.18.0.2",str(family_port))!="receipt":
            raise RuntimeError("Missing child receipt for "+action)
    if not family("Block","must-reject",str(family_port)).startswith("denied "):
        raise RuntimeError("Missing Block on family child")
    print("P3-16 admitted helper paths and WFP passed",flush=True)
    # A first-use helper can appear after an update while the launcher
    # is running. No delay, readiness check, IPC or polling before its socket.
    late=root/"TunnelOnly"/"late.exe"
    shutil.copyfile(exe,late)
    family("TunnelOnly","sink",image=late.name)
    print("P3-16 late child state",subprocess.check_output([exe,"command","status",session],text=True,timeout=5),flush=True)
    sink.check(False)
    inventory(44)
    print("P3-16 late helper protected from first socket",flush=True)
    # Hold the parent running before materializing the executable. Do not
    # inadvertently give the monitor a head start from launching the parent.
    family("TunnelOnly","sink",image="instant.exe")
    sink.check(False)
    inventory(52)
    print("P3-16 running launcher, immediate child protected",flush=True)
    family("TunnelOnly","sink",image="native-new.exe")
    sink.check(False)
    inventory(60)
    print("P3-16 native first socket protected",flush=True)
    # A PE with a .com suffix is deliberately invisible to *.exe watchers
    # and pre-admission. This isolates the preinstalled ALE folder rule.
    for name in ("x.com", "nested/another-name.com"):
        path=root/"TunnelOnly"/name
        path.parent.mkdir(exist_ok=True)
        shutil.copyfile(root/"first_socket.exe",path)
        subprocess.run([path],timeout=6,check=True)
        sink.check(False)
        inventory(60)
    # Identical binary and similarly named siblings must be unaffected
    # outside the installation folder except for system DNS containment.
    for sibling in ("TunnelOnly2","TunnelOnly]","TunnelOnlx","TunnelOnly-long"):
        folder=root/sibling
        folder.mkdir()
        image=folder/"x.com"
        shutil.copyfile(root/"first_socket.exe",image)
        subprocess.run([image],timeout=6,check=True)
        sink.check_unprotected()
    print("P3-16 folder isolation and sibling positive controls passed",flush=True)
finally:
    try:
        if connected:
            command("disconnect")
            wait_state(["Disconnected"])
            require_idle()
    finally:
        try:
            held_flows.close()
        finally:
            sink.close()
positive("after",locked)
subprocess.run([exe,"pause-checks"],check=True,timeout=150)
require_idle()
print("reset active session with administrator command",flush=True)
session=str(uuid.uuid4())
command("connect")
wait_state(["Verifying"])
inventory(20)
subprocess.run([root/"PersonalVPN.exe","--reset-wfp"],check=True,timeout=35)
wait_state(["Disconnected"])
require_idle()
positive("reset",locked)
if control_failure is not None:
    raise control_failure
print("PASS service, scoped GetAddrInfo, TCP/UDP, core loss and explicit disconnect")
