"""GTK views over the same operations used by personal-vpn."""
from pathlib import Path
import time

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib, Gdk
import client
import operations as ops
import policy
from profiles import Problem


def button(label, fn):
    b = Gtk.Button(label=label, hexpand=True)
    b.connect("clicked", lambda *_: fn())
    return b


def group(*items):
    box = Gtk.Box(spacing=6, homogeneous=True)
    for child in items:
        box.add(child)
    return box


def combo(values, active):
    widget = Gtk.ComboBoxText()
    for value in values:
        widget.append(value, value.replace("TunnelOnly", "Tunnel Only"))
    widget.set_active_id(active)
    widget.get_cells()[0].set_property("ellipsize", 3)
    return widget


def caption(title, style="caption"):
    label = Gtk.Label(label=title, wrap=True, xalign=0)
    label.set_max_width_chars(34)
    label.get_style_context().add_class(style)
    return label


def choose(parent, save=False):
    dialog = Gtk.FileChooserDialog(title="Export to a new file" if save else "Select file",
                                   transient_for=parent, action=Gtk.FileChooserAction.SAVE
                                   if save else Gtk.FileChooserAction.OPEN)
    dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Select", Gtk.ResponseType.OK)
    path = dialog.get_filename() if dialog.run() == Gtk.ResponseType.OK else None
    dialog.destroy()
    return path


class Panels:
    def confirm(self, message):
        d = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.WARNING,
                              buttons=Gtk.ButtonsType.OK_CANCEL, text=message)
        yes = d.run() == Gtk.ResponseType.OK
        d.destroy()
        return yes

    def perform(self, fn, page=None):
        try:
            fn()
            if page:
                self.open_page(page)
            self.poll()
        except (OSError, ValueError, Problem, KeyError) as e:
            d = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.ERROR,
                                  buttons=Gtk.ButtonsType.CLOSE,
                                  text=str(e) if isinstance(e, Problem) else "Check the file, values and permissions.")
            d.run()
            d.destroy()

    def task(self, fn, result=False):
        from desktop import async_call
        self.busy = True
        self.draw_state()
        def done(value, error):
            self.busy = False
            self.note.set_text(error or (value if result else ""))
            self.poll()
            if self.page == "Inspector":
                self.open_page("Inspector")
        async_call(fn, done)

    def apply_changes(self):
        if self.confirm("Apply & reconnect releases existing protection until the next session starts. Continue?"):
            self.task(ops.apply)

    def diagnosis(self):
        if self.confirm("Test the physical connection with a direct HTTP request to 1.1.1.1? "
                        "This may expose your real IP. Active locks will stay in place."):
            self.task(ops.diagnose, True)

    def open_page(self, page):
        self.page = page
        for b, active in ((self.home_tab, page == "Home"), (self.settings_tab, page != "Home")):
            context = b.get_style_context()
            (context.add_class if active else context.remove_class)("selected")
        self.stack.set_visible_child_name("home" if page == "Home" else "settings")
        if page == "Home":
            self.draw_state()
            return
        for widget in self.panel.get_children():
            widget.destroy()
        box = self.panel
        if page != "Settings":
            box.add(button("‹   Settings", lambda: self.open_page("Settings")))
        box.add(caption(page, "heading"))
        tun = self.modes.get_active_id() == "tun"
        prefs = client.settings()
        if page == "Settings":
            for item in ("VPN configure", "App Tunnel", "Site Tunnel", "Routing presets", "Inspector"):
                label = item
                if item == "Inspector" and self.running.get("phase") in ("Degraded", "Paused", "Action required"):
                    label += "   •"
                if item == "App Tunnel" and not tun:
                    label += " · TUN only"
                b = button(label, lambda p=item: self.open_page(p))
                b.set_sensitive(item != "App Tunnel" or tun)
                box.add(b)
            self.switch("light", "Light theme", prefs)
            box.add(caption("Peregrine  ·  " + (client.LIB / "VERSION").read_text().strip()))
        elif page == "Routing presets":
            for key, label in (("lan", "LAN Direct"), ("mesh", "ZeroTier / Tailscale"),
                               ("dns_shield", "DNS Shield")):
                self.switch(key, label, prefs).set_sensitive(tun)
            b = button("Game Direct  ·  Choose app", lambda: self.editor("app", action="Bypass"))
            b.set_sensitive(tun)
            box.add(b)
            box.add(caption("App Bypass uses policy_direct. Eligible local prefixes use os_excluded. "
                            "Check the active path in Inspector."))
        elif page == "VPN configure":
            name, proto = self.profiles.get_active_id(), self.protocols.get_active_id()
            if name and proto:
                b = button("Edit server  ·  " + proto, lambda: self.perform(lambda: self.server(name, proto)))
                b.set_sensitive(not self.live)
                box.add(b)
            for key, label in (("auto_recover", "Automatic recovery"), ("kill_switch", "Kill Switch · TUN"),
                               ("ipv6_dns", "IPv6 DNS · TUN"), ("system_proxy", "GNOME system proxy"),
                               ("chain_reality", "Upstream HTTP · REALITY proxy")):
                w = self.switch(key, label, prefs)
                w.set_sensitive((tun if key in ("kill_switch", "ipv6_dns") else
                                 not tun if key in ("system_proxy", "chain_reality") else True) or prefs[key])
            box.add(button("Local ports", lambda: self.ports(prefs)))
            box.add(caption("Kill Switch blocks this computer’s unprotected outbound traffic. "
                            "Disconnect explicitly to release it."))
        elif page == "Inspector":
            self.inspect()
        else:
            self.rules_page("app" if page == "App Tunnel" else "site", prefs)
        box.show_all()
        self.settings_scroll.get_vadjustment().set_value(0)

    def switch(self, key, label, prefs):
        switch = Gtk.Switch(active=prefs[key], halign=Gtk.Align.END, valign=Gtk.Align.CENTER)
        def changed(_, new):
            def save():
                ops.change(key, value=new)
                switch.set_state(new)
                if key == "light":
                    self.theme()
            self.perform(save)
            return True
        switch.connect("state-set", changed)
        row = Gtk.Box(spacing=6)
        row.pack_start(caption(label, "body"), True, True, 0)
        row.pack_end(switch, False, False, 0)
        self.panel.add(row)
        return switch

    def form(self, title, fields):
        dialog = Gtk.Dialog(title=title, transient_for=self, modal=True, default_width=348)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Save", Gtk.ResponseType.OK)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7, margin=16)
        for label, widget in fields:
            if label:
                box.add(Gtk.Label(label=label, xalign=0))
            box.add(widget)
        dialog.get_content_area().add(box)
        dialog.show_all()
        accepted = dialog.run() == Gtk.ResponseType.OK
        dialog.hide()
        return dialog, accepted

    def server(self, name, proto):
        p = client.read(name)[proto]
        fields = [(label, Gtk.Entry(text=str(p[k]))) for label, k in
                  (("Server IP · both protocols", "server"), ("Port", "port"), ("TLS server name", "sni"))]
        fp = combo(("chrome", "firefox", "edge", "safari"), p.get("fingerprint", "chrome"))
        dialog, ok = self.form(name, fields + ([("Fingerprint", fp)] if proto == "reality" else []))
        try:
            if ok:
                ops.edit_profile(name, proto, *(e.get_text() for _, e in fields), fp.get_active_id())
                self.refresh_latency()
        finally:
            dialog.destroy()

    def ports(self, s):
        fields = [(key, Gtk.SpinButton.new_with_range(1024, 65535, 1)) for key in policy.PORTS]
        for key, field in fields:
            field.set_value(s["ports"][key])
        dialog, ok = self.form("Local ports", fields)
        if ok:
            self.perform(lambda: ops.change("ports", value={k: w.get_value_as_int() for k, w in fields}))
        dialog.destroy()

    def rules_page(self, key, prefs):
        box = self.panel
        section = prefs[key]
        box.add(caption("Default action"))
        default = combo(policy.MODES, section["mode"])
        default.connect("changed", lambda w: self.perform(
            lambda: ops.change(key, mode=w.get_active_id()), self.page))
        box.add(default)
        if key == "app":
            box.add(group(button("Open apps", lambda: self.editor(key, running=True)),
                          button("+ Choose app", lambda: self.editor(key))))
        else:
            box.add(button("+ Add domain or IP", lambda: self.editor(key)))
            box.add(group(button("Import", lambda: self.transfer("import")),
                          button("Export", lambda: self.transfer("export"))))
        if not section["rules"]:
            box.add(caption("No exceptions yet. Add a rule to override the default."))
            return
        filter_by = combo(("All",) + (policy.APP_ACTIONS if key == "app" else policy.ACTIONS), "All")
        box.add(filter_by)
        for i, r in enumerate(section["rules"], 1):
            row = Gtk.Box(spacing=4)
            path = r["target"]
            bad = key == "app" and not policy.usable(path)
            name = Path(path).name if key == "app" else r["name"] or path
            title = Gtk.Label(label=("!  " if bad else "") + name, xalign=0, ellipsize=3, max_width_chars=14)
            if bad:
                title.get_style_context().add_class("error")
            title.set_tooltip_text(("Missing executable · edit to repair\n" if bad else "") + path)
            row.pack_start(Gtk.Image.new_from_icon_name("application-x-executable" if key == "app" else
                           "web-browser" if r["kind"] == "Domain" else "network-wired", Gtk.IconSize.MENU),
                           False, False, 0)
            row.pack_start(title, True, True, 0)
            row.pack_start(caption(r["action"].replace("TunnelOnly", "Tunnel Only")), False, False, 0)
            for icon, label, callback in (
                    ("document-edit-symbolic", "Edit", lambda _, n=i: self.editor(key, n)),
                    ("edit-delete-symbolic", "Delete", lambda _, n=i: self.confirm("Delete this exception?") and
                     self.perform(lambda: ops.change(key, index=n), self.page))):
                b = Gtk.Button.new_from_icon_name(icon, Gtk.IconSize.BUTTON)
                b.set_tooltip_text(label)
                b.connect("clicked", callback)
                row.pack_start(b, False, False, 0)
            box.add(row)
            filter_by.connect("changed", lambda w, item=row, a=r["action"]:
                              item.set_visible(w.get_active_id() in ("All", a)))
        box.add(caption("Apply changes by reconnecting. A red ! marks a missing executable."))

    def editor(self, key, index=None, action="Tunnel", running=False):
        item = client.settings()[key]["rules"][index-1] if index else {}
        path = Gtk.Entry(text=item.get("target", ""), placeholder_text="example.org, video.example.org")
        route = combo(policy.APP_ACTIONS if key == "app" else policy.ACTIONS, item.get("action", action))
        if key == "app":
            helpers = Gtk.CheckButton(label="Include helpers in this folder")
            helpers.set_active(item.get("helpers", False))
            def browse():
                selected = choose(self)
                if selected:
                    path.set_text(selected)
                return selected
            fields = []
            if running:
                apps = Gtk.ComboBoxText()
                apps.get_cells()[0].set_property("ellipsize", 3)
                for value in ops.processes():
                    apps.append(value, Path(value).name + " · " + value)
                apps.connect("changed", lambda w: path.set_text(w.get_active_id() or ""))
                apps.set_active(0)
                fields.append(("Open apps", apps))
            elif not index and not browse():
                return
            fields.extend([("Executable", path), ("", button("Browse", browse)), ("", helpers)])
        else:
            name = Gtk.Entry(text=item.get("name", ""))
            kind = combo(("IP", "Domain"), item.get("kind", "Domain"))
            fields = [("Group name · optional", name), ("Type", kind), ("Comma-separated targets", path)]
        dialog, ok = self.form("Edit exception" if index else "Add exception", fields + [("Action", route)])
        if ok:
            rule = dict(target=path.get_text().strip(), action=route.get_active_id())
            rule.update(dict(helpers=helpers.get_active()) if key == "app" else
                        dict(kind=kind.get_active_id(), name=name.get_text().strip()))
            self.perform(lambda: ops.change(key, rule=rule, index=index),
                         "App Tunnel" if key == "app" else "Site Tunnel")
        dialog.destroy()

    def transfer(self, op):
        filename = choose(self, op != "import")
        if not filename:
            return
        if op == "import":
            if self.confirm("Replace the saved Site Tunnel rules with the selected file?"):
                self.perform(lambda: ops.change("site", site_file=filename), "Site Tunnel")
        elif op == "export":
            self.perform(lambda: ops.export_sites(filename))
        else:
            self.perform(lambda: ops.save_export(filename, ops.logs()))

    def inspect(self):
        box = self.panel
        self.summary = caption("")
        box.add(self.summary)
        box.add(group(button("Clear", lambda: self.perform(lambda: ops.logs(clear=True), "Inspector")),
                      button("Export", lambda: self.transfer("logs")), button("Diagnose", self.diagnosis)))
        self.trace = Gtk.TextView(editable=False, wrap_mode=Gtk.WrapMode.WORD_CHAR,
                                  monospace=True, cursor_visible=False, left_margin=10, right_margin=10)
        scroll = Gtk.ScrolledWindow(min_content_height=260)
        scroll.add(self.trace)
        box.pack_start(scroll, True, True, 0)
        self.old_log = ""
        self.refresh_log()
        def tail():
            if self.page == "Inspector":
                a = scroll.get_vadjustment()
                a.set_value(a.get_upper() - a.get_page_size())
            return False
        GLib.timeout_add(100, tail)

    def refresh_log(self):
        data = self.running
        self.summary.set_text(" · ".join(str(data.get(k, "—")) for k in ("phase", "cause")) +
                              "\nbypass_mode = " + data.get("bypass_mode", "—") +
                              "\nLocked apps  " + str(data.get("locks", 0)) +
                              "   ·   Guard  " + data.get("guard", "—"))
        lines = "\n".join(time.strftime("%H:%M:%S", time.localtime(e["time"])) +
                          "  " + e["phase"] + "\n" + e["cause"] for e in ops.logs(info=data))
        buf = self.trace.get_buffer()
        if lines != self.old_log:
            if lines.startswith(self.old_log):
                buf.insert(buf.get_end_iter(), lines[len(self.old_log):])
            else:
                buf.set_text(lines)
            self.old_log = lines

    def tray(self):
        try:
            gi.require_version("AyatanaAppIndicator3", "0.1")
            from gi.repository import AyatanaAppIndicator3 as App
        except (ImportError, ValueError):
            return
        self.indicator = App.Indicator.new("personal-vpn", "personal-vpn", App.IndicatorCategory.APPLICATION_STATUS)
        menu = Gtk.Menu()
        self.tray_entries = {}
        self.menu_items = None
        def show(page):
            self.open_page(page)
            self.present()
        def quit_session():
            from desktop import async_call
            def done(_, error):
                if error:
                    self.note.set_text(error)
                    self.present()
                else:
                    self.destroy()
            async_call(client.disconnect, done)
        for label, fn in (("Personal VPN", None), ("Show Personal VPN", lambda: show("Home")), ("Hide", self.hide),
                          ("Connect", lambda: self.power.clicked()),
                          ("Profiles", None), ("Protocol", None), ("Capture mode", None),
                          ("Pause", lambda: self.task(lambda: ops.control("pause"))),
                          ("Retry now", lambda: self.task(lambda: ops.control("retry"))),
                          ("Apply changes", self.apply_changes),
                          ("Settings", lambda: show("Settings")), ("Inspector", lambda: show("Inspector")),
                          ("Export logs", lambda: self.transfer("logs")),
                          ("Clear logs", lambda: self.perform(lambda: ops.logs(clear=True))),
                          ("Copy exit IP", lambda: self.copy_ip()), ("Disconnect & exit", quit_session)):
            item = Gtk.MenuItem(label=label)
            self.tray_entries[label] = item
            if fn:
                item.connect("activate", lambda _, f=fn: f())
            menu.add(item)
        menu.show_all()
        self.has_tray = False
        self.indicator.connect("connection-changed", lambda _, connected: setattr(self, "has_tray", connected))
        self.indicator.set_menu(menu)
        self.indicator.set_status(App.IndicatorStatus.ACTIVE)
        self.connect("delete-event", lambda *_: self.has_tray and self.hide_on_delete())

    def update_tray(self):
        if not hasattr(self, "tray_entries"):
            return
        t = self.tray_entries
        t["Personal VPN"].set_label("Personal VPN · " + self.state.get_text())
        t["Personal VPN"].set_sensitive(False)
        t["Connect"].set_label(self.label.get_text())
        t["Connect"].set_sensitive(self.power.get_sensitive())
        t["Pause"].set_sensitive(self.pause.get_visible() and not self.busy)
        t["Retry now"].set_sensitive(bool(self.live) and not self.busy)
        t["Apply changes"].set_sensitive(self.apply.get_visible() and not self.busy)
        t["Copy exit IP"].set_sensitive(bool(self.running.get("exit_ip")))
        options = (("Profiles", self.profiles), ("Protocol", self.protocols), ("Capture mode", self.modes))
        signature = tuple((w.get_active_id(), tuple(r[0] for r in w.get_model())) for _, w in options)
        for title, picker in options:
            t[title].set_sensitive(picker.get_sensitive())
            if signature != self.menu_items:
                sub = Gtk.Menu()
                for i, row in enumerate(picker.get_model()):
                    choice = Gtk.MenuItem(label=("✓  " if i == picker.get_active() else "") + row[0])
                    choice.connect("activate", lambda _, w=picker, n=i: w.set_active(n))
                    sub.add(choice)
                sub.show_all()
                t[title].set_submenu(sub)
        self.menu_items = signature

    def copy_ip(self):
        address = self.running.get("exit_ip")
        if address:
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(address, -1)
