"""A second, independent test link records non-PersonalVPN egress.
Synthetic addresses only. The service has no exception for this LUID.
"""
import ctypes as c
import ipaddress
import os
import subprocess
import threading
import time

class Sink:
    def __init__(self, root):
        if os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
            raise RuntimeError("Hosted fixture only")
        dll = c.WinDLL(str(root / "cores" / "wintun.dll"), use_last_error=True)
        p = c.c_void_p
        dll.WintunCreateAdapter.argtypes = [c.c_wchar_p,c.c_wchar_p,p]
        dll.WintunCreateAdapter.restype = p
        dll.WintunStartSession.argtypes = [p,c.c_uint32]
        dll.WintunStartSession.restype = p
        dll.WintunReceivePacket.argtypes = [p,c.POINTER(c.c_uint32)]
        dll.WintunReceivePacket.restype = p
        dll.WintunReleaseReceivePacket.argtypes = [p,p]
        dll.WintunEndSession.argtypes = [p]
        dll.WintunCloseAdapter.argtypes = [p]
        self.dll = dll
        self.device = dll.WintunCreateAdapter("PvnLabSink","PvnLabSink",None)
        if not self.device:
            raise c.WinError(c.get_last_error())
        self.session = dll.WintunStartSession(self.device, 0x400000)
        if not self.session:
            raise c.WinError(c.get_last_error())
        for addr,prefix in (("10.226.171.1","24"),("2001:db8:1::1","64")):
            subprocess.run(["powershell.exe","-NoProfile","-Command",
                f"New-NetIPAddress -InterfaceAlias PvnLabSink -IPAddress {addr} -PrefixLength {prefix} -PolicyStore ActiveStore -ErrorAction Stop | Out-Null"],check=True)
        # Use host routes in the active store. GitHub images may already
        # have more specific IPv4 routes than the attached test subnet.
        for target,hop in (("10.226.171.42/32","0.0.0.0"),("2001:db8:1::42/128","::")):
            subprocess.run(["powershell.exe","-NoProfile","-Command",
                f"New-NetRoute -DestinationPrefix {target} -NextHop {hop} -InterfaceAlias PvnLabSink -RouteMetric 1 -PolicyStore ActiveStore -ErrorAction Stop | Out-Null"],check=True)
        subprocess.run(["powershell.exe","-NoProfile","-Command",
            "Get-NetIPAddress -InterfaceAlias PvnLabSink | Select-Object AddressState,InterfaceIndex,IPAddress; Get-NetRoute -InterfaceAlias PvnLabSink | Format-Table InterfaceIndex,DestinationPrefix,NextHop"],check=True)
        self.seen = []
        self.done = threading.Event()
        self.thread = threading.Thread(target=self.capture,daemon=True)
        self.thread.start()
        time.sleep(2)

    def capture(self):
        size = c.c_uint32()
        while not self.done.is_set():
            packet = self.dll.WintunReceivePacket(self.session, c.byref(size))
            if not packet:
                if c.get_last_error() != 259:
                    raise c.WinError(c.get_last_error())
                time.sleep(.003)
                continue
            data = c.string_at(packet,size.value)
            self.dll.WintunReleaseReceivePacket(self.session,packet)
            v = data[0] >> 4
            if v == 4:
                addr,proto,pos = data[16:20],data[9],(data[0]&15)*4
            elif v == 6:
                addr,proto,pos = data[24:40],data[6],40
            else:
                continue
            if proto in (6,17) and str(ipaddress.ip_address(addr)) in ("10.226.171.42","2001:db8:1::42"):
                self.seen.append((v,proto,int.from_bytes(data[pos+2:pos+4],"big")))

    def check(self, expected):
        time.sleep(.25)
        if not self.thread.is_alive():
            raise RuntimeError("Packet sink stopped")
        sample = list(self.seen)
        print("non-TUN sink packets",len(sample),"distinct",sorted(set(sample)),flush=True)
        if expected:
            required = {(v,p,port) for v in (4,6) for p in (6,17) for port in (53,853,443,6550)}
            if not required.issubset(sample):
                raise RuntimeError("Missing physical endpoint control packets")
            self.seen.clear()
        elif sample:
            raise RuntimeError("TunnelOnly packet reached the non-TUN link")

    def check_unprotected(self):
        time.sleep(.25)
        sample = set(self.seen)
        print("non-TUN sibling control",sorted(sample),flush=True)
        expected = {(v,p,port) for v in (4,6) for p in (6,17) for port in (443,6550)}
        if not self.thread.is_alive() or sample != expected:
            raise RuntimeError("Folder over-block or physical DNS leak on sibling")
        self.seen.clear()

    def close(self):
        self.done.set()
        self.thread.join()
        self.dll.WintunEndSession(self.session)
        self.dll.WintunCloseAdapter(self.device)
