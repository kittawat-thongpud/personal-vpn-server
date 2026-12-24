"""Seed the installed signed legacy application through its real release UI."""
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

assert os.environ["RUNNER_ENVIRONMENT"] == "github-hosted"
package="dev.personalvpn.client"

def shell(*args):
    return subprocess.check_output(["adb","shell",*map(str,args)],timeout=25,text=True)

def wait(label, editable=False, tap=True):
    deadline=time.monotonic()+32
    seen=[]
    while time.monotonic()<deadline:
        time.sleep(.6)
        path="/sdcard/peregrine-upgrade.xml"
        out=shell("uiautomator","dump",path)
        if "dumped to" not in out:
            continue
        root=ET.fromstring(shell("cat",path))
        seen=[]
        for node in root.iter("node"):
            a=node.attrib
            if a.get("package")!=package: continue
            text=a.get("text","")
            if text: seen.append(text[:42])
            if (a.get("class")=="android.widget.EditText" if editable else (text==label or (label=="127.0.0.1" and label in text))):
                left,top,right,bottom=map(int,re.findall(r"\d+",a["bounds"]))
                if right<=left or bottom<=top: continue
                if tap: shell("input","tap",(left+right)//2,(top+bottom)//2)
                return
        if "While using the app" in seen or "Not now" in seen or "Later" in seen:
            shell("input","keyevent","KEYCODE_BACK")
    raise RuntimeError(f"Missing {label} in synthetic test screen {seen}")

# The fixture cannot initiate a connection to a deployed server.
if sys.argv[1]=="seed":
    shell("am","start","-W","-n",package+"/.MainActivity","-a","dev.personalvpn.TEST_HOME")
    wait("Add a server profile")
    wait("Paste links")
    wait("links",True)
    shell("input","text","hy2://fixture@127.0.0.1:443")
    shell("input","keyevent","KEYCODE_BACK")
    wait("Import")
    wait("127.0.0.1",tap=False)
    shell("am","force-stop",package)
else:
    assert sys.argv[1]=="verify"
    wait("127.0.0.1",tap=False)
    print("P4-15 retained the synthetic 0.9.8 profile across a signed in-place upgrade")
