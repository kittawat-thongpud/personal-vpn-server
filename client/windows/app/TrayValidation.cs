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
        var sent = new List<object>();
        string current="initial";
        void Report(string name,object detail) => NativeTrayValidation.TraceInput(System.Text.Json.JsonSerializer.Serialize(
            new { at=DateTime.UtcNow, mode=current, name, count=commands.Count, sequence=sent.ToArray(), detail }));
        NativeTrayMenu? selection=null;
        using var tray = new TrayHost(() => state, command => {
            commands.Add(command);
            sent.Add(new { at=DateTime.UtcNow, command, id=selection?.Selection ?? 0 });
            if(current!="model") Report("dispatched",new {command});
            return Task.CompletedTask;
        }, exception => throw exception, visible: false);
        selection=tray.PopupForTest;
        selection.Trace=Report;
        var longTip=TrayHost.Tooltip(state with { Cause=new string('x',150) });
        Assert(longTip.Length<=63 && longTip.EndsWith("…"),"Tooltip did not safely truncate");
        Assert(Enum.GetNames<VpnState>().Select(TrayHost.Signal).Distinct().Count()==5,"Missing semantic tray signal");
        var popup = tray.MenuForTest;
        Assert(popup.Items.Count == 0, "The first popup fixture was prepopulated.");
        tray.Rebuild(); selection.ValidateDefinition(popup.Items);
        bool interactive=true;
        foreach(string mode in new[]{"escape","outside","escape","selection"})
        {
            current=mode;
            int before=commands.Count;
            int opens=selection.Opens;
            try
            {
                Assert(selection.Ready && selection.ActiveMenu==IntPtr.Zero,"Stale menu before input");
                interactive=NativeTrayValidation.Check(tray,mode);
                Assert(interactive && selection.Opens==opens+1,"Exactly one native menu must open");
                // Dismissal cannot convert an unmatched left release into Open.
                tray.Release(Forms.MouseButtons.Left).GetAwaiter().GetResult();
                Report("after-dismissal",new { selection.Selection,selection.LastError,selection.SelectedCommand,selection.CommandMessages });
                Assert(selection.Ready && selection.CommandMessages==0,"Stale handoff or secondary command");
                if(mode=="selection")
                    Assert(selection.Selection!=0 && selection.SelectedCommand=="open" && commands.Count==before+1 && commands[^1]=="open",
                        "Expected exactly one native Open selection");
                else
                    Assert(selection.Selection==0 && selection.LastError==0 && commands.Count==before,
                        "Dismissal must return zero without dispatch");
            }
            catch(Exception ex)
            {
                Report("failed",new {ex.Message,selection.LastResult});
                throw;
            }
        }
        Assert(commands.SequenceEqual(new[] { "open" }), "Native selection dispatched twice or dismissal triggered an action.");
        current="model";
        selection.Trace=null;
        sent.Clear();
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
        Assert(menu["release"].Enabled && menu["release"].Text=="Disconnect","Pending edits must retain an explicit Disconnect.");
        Assert(!menu["protocol:REALITY"].Enabled && menu["connect"].Text == "Apply & reconnect", "Unsupported protocol or dirty state incorrect.");
        tray.Dispose(); tray.Dispose(); tray.Update();
        result.Add("tray menu state, dispatch, profile / protocol checks, busy guards and idempotent disposal");
        CaptureCapabilities.EnsureAvailable("Proxy"); CaptureCapabilities.EnsureAvailable("TUN");
        result.Add("verified native TUN components and Administrator capability"); return result;
    }
}
