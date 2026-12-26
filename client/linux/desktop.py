"""GTK 3 frontend. Service operations never block the GTK event loop."""
import threading
from pathlib import Path

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk
import client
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


class Home(Gtk.Window):
    def __init__(self):
        super().__init__(title="Personal VPN · Peregrine", icon_name="personal-vpn")
        self.set_default_size(440, 710)
        self.set_size_request(330, 400)
        self.get_style_context().add_class("pvn")
        css = Gtk.CssProvider()
        css.load_from_data(STYLE)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css, 600)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.add(scroll)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=11, margin=18)
        scroll.add(body)
        body.add(line("Home", "heading"))
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        card.get_style_context().add_class("card")
        body.add(card)
        controls = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9, margin=15)
        card.add(controls)
        self.profiles = Gtk.ComboBoxText()
        self.profiles.set_tooltip_text("Select a saved server profile")
        self.profiles.connect("changed", self.profile_changed)
        self.modes, self.protocols = Gtk.ComboBoxText(), Gtk.ComboBoxText()
        self.modes.append("proxy", "Local proxy")
        self.modes.append("tun", "TUN")
        self.modes.set_active(0)
        self.modes.connect("changed", lambda *_: self.draw_state())
        controls.add(line("Server profile", "caption", 0))
        controls.add(self.profiles)
        for widget in (self.profiles, self.modes, self.protocols):
            widget.get_cells()[0].set_property("ellipsize", 3)
        row = Gtk.Box(spacing=8, homogeneous=True)
        row.add(self.protocols)
        row.add(self.modes)
        controls.add(row)
        actions = Gtk.Box(spacing=8, homogeneous=True)
        self.add_button = Gtk.Button(label="Import profile")
        self.remove = Gtk.Button(label="Remove")
        self.add_button.connect("clicked", self.pick)
        self.remove.connect("clicked", self.delete)
        actions.add(self.add_button)
        actions.add(self.remove)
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
        body.pack_start(self.power, True, True, 8)
        self.note = line("", "warning")
        self.note.set_no_show_all(True)
        self.note.connect("notify::label", lambda label, *_: label.set_visible(bool(label.get_text())))
        body.add(self.note)
        body.add(line("Closing this window keeps the VPN running.\nUse Disconnect to stop it.", "caption"))
        self.live = None
        self.running = {}
        self.busy = self.polling = False
        self.operation = 0
        self.refresh_profiles()
        self.poll()
        GLib.timeout_add_seconds(3, self.poll)

    def refresh_profiles(self, selected=None):
        self.profiles.remove_all()
        for name in client.names():
            self.profiles.append(name, name)
        if not selected or not self.profiles.set_active_id(selected):
            self.profiles.set_active(0)
        self.draw_state()

    def profile_changed(self, *_):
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
            async_call(client.status, update)
        return True

    def draw_state(self):
        self.live = next((m for m in ("tun", "proxy") if self.running.get(m) in client.LIVE), None)
        mode = self.live or self.modes.get_active_id()
        if self.live and self.modes.get_active_id() != mode:
            self.modes.set_active_id(mode)
        state = self.running.get(mode)
        connected = state == "active"
        starting = state == "activating"
        editing = not self.live and not self.busy
        for widget in (self.profiles, self.protocols, self.modes, self.add_button):
            widget.set_sensitive(editing)
        self.remove.set_sensitive(editing and bool(self.profiles.get_active_id()))
        self.power.set_sensitive(starting or (not self.busy and state != "deactivating" and
                                 (connected or bool(self.protocols.get_active_id()))))
        self.state.set_text("Connected" if connected else "Disconnecting" if state == "deactivating"
                            else "Connecting" if starting or self.busy else "Disconnected")
        self.label.set_text("Disconnect" if connected else "Cancel" if starting else
                            "Stopping" if state == "deactivating" else "Starting" if self.busy else "Connect")
        style = self.power.get_style_context()
        for key, on in (("live", connected), ("pending", starting)):
            (style.add_class if on else style.remove_class)(key)
        self.hint.set_text(("TUN · System-wide routing" if connected else "TUN changes routes for this computer.")
                           if mode == "tun" else client.proxy_info(self.running).replace("   ·   ", "\n") if connected
                           else "Local proxy · Configure each app to use the proxy.")

    def toggle(self, *_):
        mode, name, proto = self.modes.get_active_id(), self.profiles.get_active_id(), self.protocols.get_active_id()
        stopping = self.live is not None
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
