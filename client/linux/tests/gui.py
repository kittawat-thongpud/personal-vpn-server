import sys
import subprocess
sys.path.insert(0,"/usr/lib/personal-vpn")
from desktop import Gtk, GLib, Home
from pathlib import Path
import time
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
    raise RuntimeError((win.state.get_text(),win.note.get_text()))

wait_for(lambda: not win.polling)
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
assert '"protocol": "reality"' in subprocess.check_output(["personal-vpn","status","--json"],text=True)
from gi.repository import Gdk
for width,height in ((360,640),(460,760)):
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
