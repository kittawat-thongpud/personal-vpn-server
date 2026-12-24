using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using Forms = System.Windows.Forms;

namespace PersonalVpn;

public static class TrayValidation
{
    private static void Assert(bool value, string reason) { if (!value) throw new InvalidOperationException(reason); }
    private static IEnumerable<Forms.ToolStripMenuItem> Items(Forms.ToolStripItemCollection items)
    {
        foreach (var item in items.OfType<Forms.ToolStripMenuItem>())
        { yield return item; foreach (var child in Items(item.DropDownItems)) yield return child; }
    }
    public static List<string> Checks()
    {
        var result = new List<string>(); var commands = new List<string>();
        var state = new TrayState("Disconnected", "REALITY", "Proxy", false, false, false, true, "—", true, true,
            new[] { new TrayProfile("test", "Japan & preview", true) });
        using var tray = new TrayHost(() => state, command => { commands.Add(command); return Task.CompletedTask; }, exception => throw exception, visible: false);
        // Exercise actual USER32 menu tracking/input from an initially empty
        // model, rather than calling ToolStrip.Show/Close with synthetic reasons.
        var popup = tray.MenuForTest;
        Assert(popup.Items.Count == 0, "The first popup fixture was prepopulated.");
        tray.Rebuild(); tray.PopupForTest.ValidateDefinition(popup.Items);
        bool interactive = NativeTrayValidation.Check(tray, "escape");
        if (interactive)
        {
            foreach (string mode in new[] { "outside", "escape", "selection" })
                if (!NativeTrayValidation.Check(tray, mode)) { interactive = false; break; }
            Assert(interactive ? commands.SequenceEqual(new[] { "open" }) : commands.Count == 0, "Native selection dispatched twice or dismissal triggered an action.");
        }
        else Assert(commands.Count == 0, "Unavailable input desktop dispatched an action.");
        commands.Clear();
        result.Add("native HMENU structure, action IDs, checked/disabled entries and submenu flags match the action model");
        result.Add(interactive ? "native input: single-request opening, pointer exit, outside click, Escape and single dispatch passed" : "native input unavailable on this desktop; Explorer/Windows 11 interaction acceptance is pending, not passed");
        var menu = Items(tray.MenuForTest.Items).Where(x => x.Name != "").ToDictionary(x => x.Name);
        Assert(menu["connect"].Enabled && !menu["reconnect"].Enabled && !menu["copy-exit"].Enabled, "Disconnected tray actions are incorrect.");
        Assert(menu["profile:test"].Checked && menu["protocol:REALITY"].Checked && menu["mode:Proxy"].Checked, "Tray selection lost.");
        menu["open"].PerformClick(); menu["logs"].PerformClick(); menu["clear-logs"].PerformClick();
        Assert(commands.SequenceEqual(new[] { "open", "logs", "clear-logs" }), "Tray action dispatched incorrectly.");
        state = state with { Status = "Connected", Running = true, ExitIp = "203.0.113.10", WindowVisible = false }; tray.Update();
        tray.Rebuild();
        menu = Items(tray.MenuForTest.Items).Where(x => x.Name != "").ToDictionary(x => x.Name);
        Assert(menu["connect"].Text == "Disconnect" && menu["reconnect"].Enabled && menu["copy-exit"].Enabled && !menu.ContainsKey("hide"), "Connected / hidden tray state incorrect.");
        state = state with { Busy = true, Status = "Verifying", Dirty = true }; tray.Rebuild(); menu = Items(tray.MenuForTest.Items).Where(x => x.Name != "").ToDictionary(x => x.Name);
        tray.PopupForTest.ValidateDefinition(tray.MenuForTest.Items);
        Assert(menu["connect"].Enabled && menu["connect"].Text == "Cancel" && !menu["reconnect"].Enabled && menu["exit"].Enabled, "Pending tray must offer Cancel before Apply and prevent duplicate connects.");
        state = state with { Busy = false, Status = "Reconnecting" }; tray.Rebuild(); menu = Items(tray.MenuForTest.Items).Where(x => x.Name != "").ToDictionary(x => x.Name);
        Assert(menu["connect"].Enabled && menu["connect"].Text == "Cancel", "Automatic recovery must also be cancellable.");
        state = state with { Status = "Paused" }; tray.Rebuild(); menu = Items(tray.MenuForTest.Items).Where(x => x.Name != "").ToDictionary(x => x.Name);
        Assert(menu["connect"].Text=="Retry" && menu["release"].Text=="Disconnect" && !menu.ContainsKey("reconnect"),"Paused must distinguish resume from releasing protection.");
        state = state with { Stopping = true }; tray.Rebuild(); menu = Items(tray.MenuForTest.Items).Where(x => x.Name != "").ToDictionary(x => x.Name);
        Assert(!menu["connect"].Enabled && menu["connect"].Text == "Stopping…", "Stop must block repeated actions during cleanup.");
        state = state with { Stopping = false, Status = "Connected", HasReality = false }; tray.Rebuild(); menu = Items(tray.MenuForTest.Items).Where(x => x.Name != "").ToDictionary(x => x.Name);
        Assert(!menu["protocol:REALITY"].Enabled && menu["connect"].Text == "Apply & reconnect", "Unsupported protocol or dirty state incorrect.");
        tray.Dispose(); tray.Dispose(); tray.Update();
        result.Add("tray menu state, dispatch, profile / protocol checks, busy guards and idempotent disposal");
        CaptureCapabilities.EnsureAvailable("Proxy"); CaptureCapabilities.EnsureAvailable("TUN");
        result.Add("verified native TUN components and Administrator capability"); return result;
    }
}
