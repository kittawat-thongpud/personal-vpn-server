import sys
import subprocess
sys.path.insert(0,"/usr/lib/personal-vpn")
from desktop import Gtk, GLib, Home
from pathlib import Path
import time
import operations as ops
import client
import json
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
assert win.tray_entries["Profiles"].get_submenu().get_children()
assert win.tray_entries["Protocol"].get_submenu().get_children()
assert win.tray_entries["Capture mode"].get_submenu().get_children()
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
assert win.tray_entries["Connect"].get_label()=="Disconnect"
assert win.tray_entries["Copy exit IP"].get_sensitive()
assert not win.tray_entries["Profiles"].get_sensitive()
win.pause.clicked()
wait_for(lambda: win.state.get_text()=="Paused" and not win.busy)
assert win.retry.get_visible()
win.retry.clicked()
wait_for(lambda: win.state.get_text()=="Connected" and not win.busy)
win.open_page("Inspector")
assert "policy_direct" in win.summary.get_text() and "Paused" in win.old_log
win.open_page("Home")
assert '"protocol": "reality"' in subprocess.check_output(["personal-vpn","status","--json"],text=True)
from gi.repository import GdkX11
for width,height in ((360,640),(460,760)):
    print("Checking GTK layout",width,height)
    win.resize(width,height)
    wait_for(lambda: tuple(win.get_size())==(width,height))
    GLib.timeout_add(300, Gtk.main_quit)
    Gtk.main()
    assert win.power.get_allocated_width() >= 180
    assert win.label.get_allocated_width() >= win.label.get_layout().get_pixel_size()[0]
    plot_bottom = win.graph.translate_coordinates(win, 0, win.graph.get_allocated_height())[1]
    tab_top = win.home_tab.translate_coordinates(win, 0, 0)[1]
    print("Graph vs nav", plot_bottom, tab_top, "compact", win.compact,
          "heights", [(type(w).__name__,w.get_allocated_height()) for w in win.body.get_children()])
    assert 0 < plot_bottom <= tab_top, (plot_bottom, tab_top)
    assert win.graph.get_pixbuf().get_width() <= win.graph.get_allocated_width()
    # X11 capture avoids Jammy's cairo assertion in Gdk.pixbuf_get_from_window.
    # Verify the actual screenshot size independently of the GTK dimensions.
    xid = GdkX11.X11Window.get_xid(win.get_window())
    path = str(Path.home()/("ubuntu-"+str(width)+".png"))
    subprocess.run(["import", "-silent", "-window", str(xid), path], check=True, timeout=8)
    size = subprocess.check_output(["identify", "-format", "%wx%h", path], text=True)
    assert size == f"{width}x{height}", size
print("GTK connected using CLI profile, cancelling through the same service")
win.power.clicked()
wait_for(lambda: win.state.get_text()=="Disconnected" and not win.busy)
assert not win.note.get_text(), win.note.get_text()
# CI has no interactive polkit agent. Keep the installed helper, systemd
# units and TUN real, substituting only the runner's authorization mechanism.
def authorize(action, profile=None):
    subprocess.run(["sudo", "-n", "/usr/lib/personal-vpn/pvn-tun", action],
                   input=json.dumps(profile).encode() if profile else b"", check=True)

client.tunnel = authorize
client.add("campus", ["/run/pvn-proof/tun.txt"])
win.refresh_profiles("campus")
win.modes.set_active_id("tun")
ops.change("app", rule=dict(target="/usr/bin/curl", action="TunnelOnly"))
win.power.clicked()
wait_for(lambda: win.state.get_text()=="Connected" and not win.busy)
assert win.running["protected"] and win.running["locks"] == 1
assert client.status()["profile"] == "campus"
win.pause.clicked()
wait_for(lambda: win.state.get_text()=="Paused" and not win.busy)
assert client.status()["guard"] == "active"
win.retry.clicked()
wait_for(lambda: win.state.get_text()=="Connected" and not win.busy)
win.power.clicked()
wait_for(lambda: win.state.get_text()=="Disconnected" and not win.busy)
assert client.status()["guard"]=="inactive"
ops.change("app", index=1)
ops.change("app", mode="Disabled")
client.profile_path("campus").unlink()
print("PASS GTK protected TUN connect, pause, retry and disconnect via installed launcher")
win.destroy()
assert not errors, errors
print("PASS GTK pages, shared App/Site rules, Inspector and pause/retry controls")
