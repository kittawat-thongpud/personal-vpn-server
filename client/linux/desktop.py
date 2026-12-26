"""GTK 3 frontend. Service operations never block the GTK event loop."""
import threading
import time
from collections import deque
from pathlib import Path

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk
import client
import operations as ops
import policy
from panels import Panels, button, group
from profiles import Problem, PROTOCOLS

STYLE = b"""
window.pvn { background: #0d1729; color: #f5f8ff; }
.pvn label { color: #f5f8ff; }
.pvn .caption { color: #b2c7e1; font-size: 0.92em; }
.pvn .heading { font-size: 1.55em; font-weight: bold; }
.pvn .card { border: 1px solid #415878; border-radius: 18px; background: #1a2b43; }
.pvn button { background: #213956; color: #f5f8ff; border: 1px solid #426488;
              min-height: 35px; border-radius: 12px; box-shadow: none; text-shadow: none; }
.pvn button:hover { background: #2d4c71; }
.pvn button:disabled { opacity: 0.62; }
.pvn .orb { background: linear-gradient(#9bcaff, #73adf6); border: 5px solid #213956;
            border-radius: 120px; box-shadow: 0 8px 12px alpha(black, .28); padding: 0; }
.pvn .orb label { color: #082038; font-weight: bold; font-size: 1.1em; }
.pvn .orb.live { background: linear-gradient(#55dfc3, #1fc09f); border-color: #153f47; }
.pvn .orb.pending { background: #235e8c; }
.pvn .orb.pending label { color: #f5f8ff; }
.pvn .warning { color: #ffba59; }
.pvn .error { color: #ff9098; }
.pvn button.selected { border-color: #80b4fa; background: #214c68; }
.pvn button.selected label { font-weight: bold; }
.pvn .traffic { color: #32d4b2; }
.pvn textview text { color: #f5f8ff; background: #172940; }
.pvn button.orb.attention { background: #f6b040; }
.pvn.light { background: #edf4ff; }
.pvn.light .card { background: #ffffff; }
.pvn.light label { color: #152d46; }
.pvn.light button { background: #d8e8fa; }
.pvn.light button.selected { background: #b4d8f8; }
.pvn.light .warning { color: #8b4800; }
.pvn.light .error { color: #ad2432; }
.pvn.light .traffic { color: #00674d; }
"""


def line(title, style="", align=.5):
    label = Gtk.Label(label=title, xalign=align, wrap=True)
    label.set_max_width_chars(42)
    if align == .5:
        label.set_justify(Gtk.Justification.CENTER)
    if style:
        label.get_style_context().add_class(style)
    return label


def async_call(task, done):
    def work():
        try:
            value, error = task(), None
        except Problem as exc:
            value, error = None, str(exc)
        except Exception:
            value, error = None, "Check permissions and the Ubuntu service."
        GLib.idle_add(done, value, error)
    threading.Thread(target=work, daemon=True).start()


class GraphImage(Gtk.Image):
    # The last rendered bitmap must not become the next window's minimum width.
    def do_get_preferred_width(self):
        return 240, 260

    def do_get_preferred_width_for_height(self, height):
        return self.do_get_preferred_width()


class Home(Gtk.Window, Panels):
    def __init__(self):
        super().__init__(title="Personal VPN · Peregrine", icon_name="personal-vpn")
        self.set_default_size(440, 795)
        self.set_size_request(330, 400)
        self.get_style_context().add_class("pvn")
        css = Gtk.CssProvider()
        css.load_from_data(STYLE)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css, 600)
        self.theme()
        self.page = "Home"
        self.samples = deque(maxlen=90)
        self.previous = None
        self.stack = Gtk.Stack(homogeneous=False)
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.add(outer)
        outer.pack_start(self.stack, True, True, 0)
        self.settings_scroll = Gtk.ScrolledWindow()
        self.settings_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=18)
        self.settings_scroll.add(self.panel)
        self.stack.add_named(self.settings_scroll, "settings")
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.stack.add_named(scroll, "home")
        self.home_tab = button("Home", lambda: self.open_page("Home"))
        self.settings_tab = button("Settings", lambda: self.open_page("Settings"))
        tabs = group(self.home_tab, self.settings_tab)
        tabs.set_margin_start(16)
        tabs.set_margin_end(16)
        tabs.set_margin_bottom(12)
        outer.pack_end(tabs, False, True, 0)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=14)
        self.body = body
        self.compact = False
        self.connect("size-allocate", self.resize_home)
        scroll.add(body)
        body.add(line("Home", "heading"))
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        card.get_style_context().add_class("card")
        body.add(card)
        controls = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7, margin=12)
        card.add(controls)
        self.profiles = Gtk.ComboBoxText()
        self.profiles.set_tooltip_text("Select a saved server profile")
        self.profiles.connect("changed", self.profile_changed)
        self.modes, self.protocols = Gtk.ComboBoxText(), Gtk.ComboBoxText()
        self.modes.append("proxy", "Local proxy")
        self.modes.append("tun", "TUN")
        self.modes.set_active(0)
        self.modes.connect("changed", self.mode_changed)
        self.latency = button("— ms", self.refresh_latency)
        self.latency.set_tooltip_text("TCP reachability to the server · click to refresh")
        header = Gtk.Box(spacing=8)
        self.latency.set_hexpand(False)
        header.pack_start(self.profiles, True, True, 0)
        header.pack_end(self.latency, False, False, 0)
        controls.add(header)
        for widget in (self.profiles, self.modes, self.protocols):
            widget.get_cells()[0].set_property("ellipsize", 3)
        row = Gtk.Box(spacing=8, homogeneous=True)
        row.add(self.protocols)
        row.add(self.modes)
        controls.add(row)
        actions = Gtk.Box(spacing=8, homogeneous=True)
        self.profile_actions = actions
        actions.set_no_show_all(True)
        self.add_button = Gtk.Button(label="Import profile")
        self.remove = Gtk.Button(label="Remove")
        self.add_button.connect("clicked", self.pick)
        self.remove.connect("clicked", self.delete)
        actions.add(self.add_button)
        actions.add(self.remove)
        self.add_button.show()
        self.remove.show()
        controls.add(actions)
        self.state = line("Checking services", "heading")
        self.hint = line("", "caption")
        body.add(self.state)
        body.add(self.hint)
        self.power = Gtk.Button(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        self.power.set_size_request(182, 182)
        self.power.get_style_context().add_class("orb")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, valign=Gtk.Align.CENTER)
        box.add(Gtk.Image.new_from_icon_name("personal-vpn", Gtk.IconSize.DIALOG))
        self.label = line("Connect")
        box.add(self.label)
        self.power.add(box)
        self.power.connect("clicked", self.toggle)
        body.pack_start(self.power, True, True, 3)
        self.note = line("", "warning")
        self.note.set_no_show_all(True)
        self.note.connect("notify::label", lambda label, *_: label.set_visible(bool(label.get_text())))
        outer.pack_start(self.note, False, True, 5)
        self.exit_label = line("", "caption")
        summary = Gtk.Box(spacing=8)
        summary.pack_start(self.exit_label, True, True, 0)
        body.add(summary)
        self.actions = Gtk.Box(homogeneous=True, spacing=6)
        body.add(self.actions)
        self.pause = button("Pause", lambda: self.task(lambda: ops.control("pause")))
        self.pause.set_hexpand(False)
        self.pause.set_no_show_all(True)
        summary.pack_end(self.pause, False, False, 0)
        self.retry = button("Retry now", lambda: self.task(lambda: ops.control("retry")))
        self.diagnose = button("Diagnose", self.diagnosis)
        self.apply = button("Apply changes", self.apply_changes)
        for item in (self.retry, self.diagnose, self.apply):
            item.set_no_show_all(True)
            self.actions.add(item)
        self.traffic = line("Traffic  ·  —", "traffic")
        self.graph = GraphImage(height_request=100)
        self.graph.connect("size-allocate", self.resize_plot)
        body.add(self.traffic)
        body.add(self.graph)
        self.live = None
        self.running = {}
        self.busy = self.polling = False
        self.operation = 0
        self.refresh_id = 0
        if policy.locks(client.settings()) or client.settings()["kill_switch"]:
            self.modes.set_active_id("tun")
        self.tray()
        self.refresh_profiles()
        self.poll()
        GLib.timeout_add_seconds(1, self.poll)
        GLib.timeout_add_seconds(300, self.refresh_latency)
        self.connect("show", lambda *_: self.open_page("Home"))

    def resize_home(self, _, allocation):
        # GTK can discard resize requests made while allocating a parent.
        # Apply the entire layout in one idle pass after the allocation.
        if (allocation.height < 710) != self.compact:
            GLib.idle_add(self.fit_home)

    def fit_home(self):
        self.compact = self.get_allocated_height() < 710
        self.body.set_spacing(3 if self.compact else 8)
        self.body.set_margin_top(8 if self.compact else 14)
        self.body.set_margin_bottom(6 if self.compact else 14)
        self.graph.set_size_request(-1, 60 if self.compact else 100)
        self.chart()
        self.body.queue_resize()
        return False

    def mode_changed(self, *_):
        if not self.live:
            try:
                policy.check_mode(client.settings(), self.modes.get_active_id())
            except Problem as e:
                self.note.set_text(str(e))
                if self.modes.get_active_id() == "proxy":
                    self.modes.set_active_id("tun")
        self.draw_state()

    def theme(self):
        style = self.get_style_context()
        (style.add_class if client.settings()["light"] else style.remove_class)("light")

    def refresh_latency(self):
        self.refresh_id += 1
        requested = self.refresh_id
        name = self.profiles.get_active_id()
        self.latency.set_label("— ms")
        def finish(ms, error):
            if requested == self.refresh_id and ms:
                self.latency.set_label(str(ms)+" ms  ↻")
        if name:
            async_call(lambda: ops.latency(name), finish)
        return True

    def measure(self):
        s = self.running
        if s.get("phase") != "Connected" or "sent" not in s:
            self.previous = None
            self.samples.clear()
            self.traffic.set_text("Traffic  ·  —")
        else:
            now, up, down = time.monotonic(), s["sent"], s["received"]
            if self.previous:
                t, a, b = self.previous
                dt = max(now-t, .01)*1024
                self.samples.append((now, max(0, up-a)/dt, max(0, down-b)/dt))
                _, x, y = self.samples[-1]
                self.traffic.set_text(f"↑ {x:.1f}   ↓ {y:.1f} KiB/s  ·  {(up+down)/1048576:.1f} MiB")
            self.previous = (now, up, down)
        self.chart()

    def resize_plot(self, widget, allocation):
        if allocation.width != getattr(self, "last_width", None):
            self.last_width = allocation.width
            GLib.idle_add(self.chart)

    def chart(self):
        import cairo
        width = max(240, self.graph.get_allocated_width()-8)
        height = 60 if self.compact else 100
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
        cr = cairo.Context(surface)
        w, h = width-66, height-32
        top = max([1]+[max(x,y) for _,x,y in self.samples])
        cr.set_source_rgb(*((.22,.35,.47) if self.get_style_context().has_class("light") else (.65,.75,.85)))
        cr.set_font_size(10)
        for i in range(3):
            cr.move_to(1, 12+i*h/2)
            cr.show_text(f"{top*(2-i)/2:.1f}")
        for i in range(5):
            cr.move_to(45+i*w/4, height-6)
            cr.show_text(str(-60+15*i)+"s")
        cr.set_line_width(.55)
        cr.set_source_rgba(.45,.60,.78,.50)
        for i in range(3):
            cr.move_to(54, 8+i*h/2)
            cr.line_to(54+w, 8+i*h/2)
        for i in range(5):
            cr.move_to(54+i*w/4, 8)
            cr.line_to(54+i*w/4, 8+h)
        cr.stroke()
        for j, color in ((1,(.1,.77,.65)),(2,(.25,.6,.99))):
            cr.set_source_rgb(*color)
            cr.set_line_width(1.8)
            for sample in self.samples:
                age = self.samples[-1][0]-sample[0]
                if age <= 60:
                    cr.line_to(54+w*(1-age/60), 8+h*(1-sample[j]/top))
            cr.stroke()
        self.graph.set_from_pixbuf(Gdk.pixbuf_get_from_surface(surface, 0, 0, width, height))

    def refresh_profiles(self, selected=None):
        self.profiles.remove_all()
        for name in client.names():
            self.profiles.append(name, name)
        if not selected or not self.profiles.set_active_id(selected):
            self.profiles.set_active(0)
        self.draw_state()

    def profile_changed(self, *_):
        self.refresh_latency()
        self.protocols.remove_all()
        name = self.profiles.get_active_id()
        if name:
            try:
                for key in client.read(name):
                    self.protocols.append(key, PROTOCOLS[key])
                self.protocols.set_active(0)
            except (OSError, ValueError, Problem):
                self.note.set_text("This profile cannot be read. Remove it and import it again.")
        self.draw_state()

    def pick(self, *_):
        dialog = Gtk.FileChooserDialog(title="Select links.txt, xray.json or hysteria.json",
                                       transient_for=self, action=Gtk.FileChooserAction.OPEN)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Next", Gtk.ResponseType.OK)
        dialog.set_select_multiple(True)
        files = dialog.get_filenames() if dialog.run() == Gtk.ResponseType.OK else []
        dialog.destroy()
        if not files:
            return
        dialog = Gtk.Dialog(title="New profile", transient_for=self, modal=True)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Import", Gtk.ResponseType.OK)
        entry = Gtk.Entry(placeholder_text="Profile name", max_length=48, margin=16)
        entry.set_text(Path(files[0]).parent.name[:48])
        dialog.get_content_area().add(entry)
        dialog.show_all()
        save = dialog.run() == Gtk.ResponseType.OK
        name = entry.get_text().strip()
        dialog.destroy()
        if save:
            self.busy = True
            self.draw_state()
            def imported(_, error):
                self.busy = False
                self.note.set_text(error or "")
                self.refresh_profiles(None if error else name)
            async_call(lambda: client.add(name, files), imported)

    def delete(self, *_):
        name = self.profiles.get_active_id()
        dialog = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.QUESTION,
                                   buttons=Gtk.ButtonsType.CANCEL, text=f"Remove saved profile {name}?")
        dialog.add_button("Remove", Gtk.ResponseType.OK)
        confirm = dialog.run() == Gtk.ResponseType.OK
        dialog.destroy()
        if confirm:
            try:
                client.profile_path(name).unlink()
                self.note.set_text("")
                self.refresh_profiles()
            except OSError:
                self.note.set_text("Could not remove profile.")

    def poll(self):
        if not self.polling:
            self.polling = True
            def update(info, error):
                self.polling = False
                was_active = self.live
                self.running = info or {}
                if self.running.get("mode") and self.running.get("profile"):
                    name = info["profile"]
                    if self.profiles.get_active_id() != name and not self.profiles.set_active_id(name):
                        self.refresh_profiles(name)
                        if self.profiles.get_active_id() != name:
                            self.profiles.set_active(-1)
                    self.protocols.set_active_id(info["protocol"])
                elif "active" in self.running.values() and not self.busy:
                    self.profiles.set_active(-1)
                elif was_active and self.profiles.get_active_id() is None and not self.busy:
                    self.refresh_profiles()
                if error:
                    self.note.set_text(error)
                self.draw_state()
                self.measure()
                if self.page == "Inspector":
                    self.refresh_log()
            async_call(client.status, update)
        return True

    def draw_state(self):
        self.live = next((m for m in ("tun", "proxy") if self.running.get(m) in client.LIVE), None)
        if self.running.get("guard") in client.LIVE:
            self.live = "tun"
        mode = self.live or self.modes.get_active_id()
        if self.live and self.modes.get_active_id() != mode:
            self.modes.set_active_id(mode)
        state = self.running.get(mode)
        phase = self.running.get("phase", "")
        connected = state == "active" and phase == "Connected"
        starting = state == "activating" or phase in ("Connecting", "Verifying", "Reconnecting")
        editing = not self.live and not self.busy
        for widget in (self.profiles, self.protocols, self.modes, self.add_button):
            widget.set_sensitive(editing)
        self.remove.set_sensitive(editing and bool(self.profiles.get_active_id()))
        self.profile_actions.set_visible(not self.live)
        self.power.set_sensitive(starting or (not self.busy and state != "deactivating" and
                                 (bool(self.live) or bool(self.protocols.get_active_id()))))
        self.state.set_text("Connected" if connected else "Disconnecting" if state == "deactivating"
                            else "Connecting" if starting or self.busy else "Disconnected")
        if phase and self.live:
            self.state.set_text(phase)
        self.label.set_text("Cancel" if starting else "Disconnect" if self.live else
                            "Stopping" if state == "deactivating" else "Starting" if self.busy else "Connect")
        style = self.power.get_style_context()
        problem = phase in ("Paused", "Degraded", "Action required")
        for key, on in (("live", connected), ("pending", starting), ("attention", problem)):
            (style.add_class if on else style.remove_class)(key)
        self.hint.set_text(("TUN · System-wide routing" if connected else "TUN changes routes for this computer.")
                           if mode == "tun" else client.proxy_info(self.running).replace("   ·   ", "\n") if connected
                           else "Local proxy · Configure each app to use the proxy.")
        if self.live and self.running.get("cause"):
            self.hint.set_text(self.running["cause"])
        self.exit_label.set_text(("Exit IP  " + self.running.get("exit_ip", "—") + "\n" +
            (f"TUN  ·  {self.running.get('locks', 0)} locked" if mode == "tun" else
            client.proxy_info(self.running).replace("   ·   ", "\n"))) if connected else "")
        self.pause.set_visible(connected)
        self.pause.set_sensitive(not self.busy)
        self.retry.set_visible(problem and state == "active")
        self.diagnose.set_visible(problem)
        self.apply.set_visible(bool(self.running.get("pending")))
        self.actions.set_visible(problem or self.apply.get_visible())
        self.actions.set_sensitive(not self.busy)
        self.update_tray()

    def toggle(self, *_):
        if self.label.get_text() == "Cancel":
            self.task(lambda: ops.control("pause"))
            return
        mode, name, proto = self.modes.get_active_id(), self.profiles.get_active_id(), self.protocols.get_active_id()
        stopping = self.live is not None
        if not stopping:
            try:
                policy.check_mode(client.settings(), mode, files=True)
            except Problem as e:
                self.note.set_text(str(e))
                return
        self.operation += 1
        request = self.operation
        self.busy = True
        self.note.set_text("")
        self.draw_state()
        def complete(_, error):
            if request != self.operation:
                return
            self.busy = False
            self.note.set_text(error or "")
            self.poll()
        async_call(lambda: client.disconnect(mode) if stopping else client.connect(name, mode, proto), complete)


def run():
    win = Home()
    win.connect("destroy", Gtk.main_quit)
    win.show_all()
    Gtk.main()
