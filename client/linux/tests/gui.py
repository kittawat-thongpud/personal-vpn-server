import sys
import subprocess
sys.path.insert(0,"/usr/lib/personal-vpn")
from desktop import Gtk, GLib, Home
from pathlib import Path
import time
import operations as ops
errors = []
def report_error(*args):
    errors.append(args[1])
    sys.__excepthook__(*args)
sys.excepthook = report_error
win = Home()
win.show_all()
def wait_for(check):
    deadline = time.monotonic() + 35
    while time.monotonic() < deadline:
        while Gtk.events_pending():
            Gtk.main_iteration()
        if check():
            return
        time.sleep(.1)
    raise RuntimeError((win.state.get_text(),win.note.get_text(),tuple(win.get_size()),
                        tuple(win.get_preferred_width()),tuple(win.graph.get_preferred_width())))

wait_for(lambda: not win.polling)
win.settings_tab.clicked()
assert win.page == "Settings"
win.open_page("VPN configure")
win.open_page("Routing presets")
win.home_tab.clicked()
win.modes.set_active_id("tun")
ops.change("app", rule=dict(target="/usr/bin/curl", action="TunnelOnly"))
win.open_page("App Tunnel")
assert "TunnelOnly" in subprocess.check_output(["personal-vpn", "app", "list"], text=True)
ops.change("app", index=1)
ops.change("app", mode="Disabled")
ops.change("site", rule=dict(kind="Domain", target="example.org,test.example", action="Block"))
win.open_page("Site Tunnel")
ops.change("site", index=1)
ops.change("site", mode="Disabled")
win.open_page("Inspector")
win.home_tab.clicked()
win.modes.set_active_id("proxy")
assert win.page == "Home"
subprocess.run(["personal-vpn", "connect", "ci", "--protocol", "hysteria2"], check=True)
win.poll()
wait_for(lambda: win.state.get_text()=="Connected")
assert win.profiles.get_active_id()=="ci" and win.protocols.get_active_id()=="hysteria2"
win.power.clicked()
wait_for(lambda: win.state.get_text()=="Disconnected" and not win.busy)
print("PASS GUI identified and stopped a CLI connection")
assert win.profiles.set_active_id("ci")
assert win.protocols.set_active_id("reality")
win.modes.set_active_id("proxy")
win.power.clicked()
wait_for(lambda: win.state.get_text()=="Connected" and not win.busy)
assert win.label.get_text()=="Disconnect"
win.pause.clicked()
wait_for(lambda: win.state.get_text()=="Paused" and not win.busy)
assert win.retry.get_visible()
win.retry.clicked()
wait_for(lambda: win.state.get_text()=="Connected" and not win.busy)
win.open_page("Inspector")
assert "policy_direct" in win.summary.get_text() and "Paused" in win.old_log
win.open_page("Home")
assert '"protocol": "reality"' in subprocess.check_output(["personal-vpn","status","--json"],text=True)
from gi.repository import Gdk
for width,height in ((360,640),(460,760)):
    print("Checking GTK layout",width,height)
    win.resize(width,height)
    wait_for(lambda: tuple(win.get_size())==(width,height))
    GLib.timeout_add(300, Gtk.main_quit)
    Gtk.main()
    assert win.power.get_allocated_width() >= 180
    assert win.label.get_allocated_width() >= win.label.get_layout().get_pixel_size()[0]
    shot=Gdk.pixbuf_get_from_window(win.get_window(),0,0,width,height)
    shot.savev(str(Path.home()/("ubuntu-"+str(width)+".png")),"png",[],[])
print("GTK connected using CLI profile, cancelling through the same service")
win.power.clicked()
wait_for(lambda: win.state.get_text()=="Disconnected" and not win.busy)
win.destroy()
assert not errors, errors
print("PASS GTK pages, shared App/Site rules, Inspector and pause/retry controls")
