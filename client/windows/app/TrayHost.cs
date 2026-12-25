using System;
using System.Collections.Generic;
using System.Drawing;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using Forms = System.Windows.Forms;

namespace PersonalVpn;

public sealed record TrayProfile(string Id, string Name, bool Selected);
public sealed record TrayState(string Status, string Protocol, string CaptureMode, bool Running,
    bool Busy, bool Dirty, bool WindowVisible, string ExitIp, bool HasReality, bool HasHysteria,
    IReadOnlyList<TrayProfile> Profiles, bool Stopping = false, string Cause = "", bool CanRetry = false, bool Locked = false);

// WinForms provides the native shell notification icon. WPF owns connection state
// and all actions run on its UI thread; this class never changes network settings.
public sealed class TrayHost : IDisposable
{
    private readonly Forms.NotifyIcon icon;
    private readonly Forms.ContextMenuStrip menu = new();
    private readonly NativeTrayMenu popup = new();
    private readonly Func<TrayState> state;
    private readonly Func<string, Task> action;
    private readonly Action<Exception> error;
    private readonly Dictionary<string, Icon> icons = new();
    private bool disposed;
    private Forms.MouseButtons armed;
    private string lastStatus = "";
    private string lastNoticeAction = "open";
    internal static string Signal(string state) => state switch
    {
        "Connected"=>PeregrineSpec.UI_NIGHT_PLUMAGE_PROTECTED,
        "Connecting" or "Verifying" or "Reconnecting" or "Disconnecting" or "Preparing"=>PeregrineSpec.UI_NIGHT_PLUMAGE_ACTIVE,
        "Paused" or "Disconnected"=>PeregrineSpec.UI_NIGHT_PLUMAGE_IDLE,
        "ActionRequired" or "Error"=>PeregrineSpec.UI_NIGHT_PLUMAGE_DANGER,
        _=>PeregrineSpec.UI_NIGHT_PLUMAGE_ATTENTION
    };
    internal static string Tooltip(TrayState s)
    {
        string text=($"Personal VPN · {s.Status} · {s.Protocol} · {s.Cause}").Replace('\n',' ').Replace('\r',' ');
        if(text.Length<=63) return text;
        int boundary=System.Globalization.StringInfo.ParseCombiningCharacters(text).Last(n=>n<=62);
        return text[..boundary]+"…";
    }
    private DateTime lastNotice = DateTime.MinValue;
    public TrayHost(Func<TrayState> state, Func<string, Task> action, Action<Exception> error, bool visible = true)
    {
        this.state = state; this.action = action; this.error = error;
        using var stream = typeof(TrayHost).Assembly.GetManifestResourceStream("PersonalVpn.TrayIcon.ico")
            ?? throw new InvalidOperationException("Application tray icon is missing.");
        using var source = new Icon(stream, new Size(32, 32));
        foreach (string color in Enum.GetNames<VpnState>().Select(Signal).Distinct())
            icons[color] = Badge(source, ColorTranslator.FromHtml(color));
        // Keep ToolStrip items only as the action model. Never show its custom
        // popup over Explorer's notification overflow panel.
        icon = new Forms.NotifyIcon { Icon = icons[Signal("Disconnected")], Text = "Personal VPN" };
        icon.MouseDown += (_, e) => Arm(e.Button);
        icon.MouseUp += async (_, e) => await Release(e.Button);
        icon.BalloonTipClicked += async (_, _) => await Dispatch(lastNoticeAction);
        Update(); icon.Visible = visible;
    }
    private static Icon Badge(Icon source, Color color)
    {
        using var bitmap = source.ToBitmap(); using var graphics = Graphics.FromImage(bitmap);
        graphics.SmoothingMode = System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
        using var outline = new SolidBrush(ColorTranslator.FromHtml(PeregrineSpec.UI_NIGHT_PLUMAGE_CANVAS)); using var fill = new SolidBrush(color);
        graphics.FillEllipse(outline, 19, 19, 13, 13); graphics.FillEllipse(fill, 21, 21, 9, 9);
        IntPtr handle = bitmap.GetHicon();
        try { using var temporary = Icon.FromHandle(handle); return (Icon)temporary.Clone(); }
        finally { DestroyIcon(handle); }
    }
    [DllImport("user32.dll")] private static extern bool DestroyIcon(IntPtr icon);
    private async Task Dispatch(string command)
    {
        if (disposed) return;
        try { await action(command); } catch (Exception exception) { error(exception); }
    }
    private Forms.ToolStripMenuItem Item(string name, string text, bool enabled = true, bool selected = false)
    {
        var item = new Forms.ToolStripMenuItem(text) { Name = name, Enabled = enabled, Checked = selected, ForeColor = ColorTranslator.FromHtml(PeregrineSpec.UI_NIGHT_PLUMAGE_PRIMARY) };
        item.Click += async (_, _) => await Dispatch(name); return item;
    }
    internal void Rebuild()
    {
        foreach (var item in menu.Items.Cast<Forms.ToolStripItem>().ToArray()) item.Dispose(); menu.Items.Clear();
        var s = state();
        menu.Items.Add(Item("status", "Personal VPN · " + s.Status + (s.Cause.Length == 0 ? "" : " · " + s.Cause), false));
        menu.Items.Add(Item("open", s.WindowVisible ? "Show Personal VPN" : "Open Personal VPN"));
        if (s.WindowVisible) menu.Items.Add(Item("hide", "Hide to tray"));
        menu.Items.Add(new Forms.ToolStripSeparator());
        var primary = ConnectionActions.Current(s.Status, s.Running, s.Busy, s.Stopping, s.Dirty);
        bool pending = primary is ConnectionAction.Cancel or ConnectionAction.Stopping;
        menu.Items.Add(Item("connect", ConnectionActions.Label(primary), ConnectionActions.Enabled(primary, s.Profiles.Count > 0)));
        if ((s.Status=="Paused" || primary==ConnectionAction.Apply) && s.Running)
            menu.Items.Add(Item("release","Disconnect",!pending));
        else menu.Items.Add(Item("reconnect", "Reconnect", s.Running && !pending));
        if (s.CanRetry && s.Status=="Reconnecting" && !s.Stopping) menu.Items.Add(Item("retry-now","Retry now"));
        var servers = new Forms.ToolStripMenuItem("Server profiles") { Enabled = !pending };
        foreach (var profile in s.Profiles) servers.DropDownItems.Add(Item("profile:" + profile.Id, profile.Name.Replace("&", "&&"), !pending, profile.Selected));
        servers.DropDownItems.Add(new Forms.ToolStripSeparator()); servers.DropDownItems.Add(Item("profiles", "Manage / import profiles…")); menu.Items.Add(servers);
        var protocols = new Forms.ToolStripMenuItem("Protocol") { Enabled = !pending };
        protocols.DropDownItems.Add(Item("protocol:REALITY", "REALITY", s.HasReality && !pending, s.Protocol == "REALITY"));
        protocols.DropDownItems.Add(Item("protocol:Hysteria 2", "Hysteria 2", s.HasHysteria && !pending, s.Protocol == "Hysteria 2")); menu.Items.Add(protocols);
        var capture = new Forms.ToolStripMenuItem("Capture mode");
        capture.DropDownItems.Add(Item("mode:Proxy", s.Locked ? "Proxy (TunnelOnly requires TUN)" : "Proxy", !pending && !s.Locked, s.CaptureMode == "Proxy"));
        capture.DropDownItems.Add(Item("mode:TUN", CaptureCapabilities.TunAvailable ? "TUN" : "TUN · in development", !pending, s.CaptureMode == "TUN")); menu.Items.Add(capture);
        menu.Items.Add(new Forms.ToolStripSeparator());
        menu.Items.Add(Item("settings", "Settings")); menu.Items.Add(Item("logs", "Open Inspector"));
        menu.Items.Add(Item("clear-logs", "Clear session logs")); menu.Items.Add(Item("export-logs", "Export session logs…"));
        menu.Items.Add(Item("copy-exit", "Copy exit IP", s.ExitIp != "—" && !string.IsNullOrWhiteSpace(s.ExitIp)));
        menu.Items.Add(new Forms.ToolStripSeparator()); menu.Items.Add(Item("exit", "Disconnect & exit"));
    }
    internal Forms.ContextMenuStrip MenuForTest => menu;
    internal NativeTrayMenu PopupForTest => popup;
#if PEREGRINE_LAB
    internal string TooltipForTest => icon.Text;
#endif
    private void Arm(Forms.MouseButtons button)
    {
        armed=popup.FreshPress ? button : Forms.MouseButtons.None;
        popup.Record("press",new { button=button.ToString(), accepted=armed==button });
    }
    internal async Task Release(Forms.MouseButtons button)
    {
        bool allowed=popup.Ready && armed==button;
        armed=Forms.MouseButtons.None;
        popup.Record("release",new { button=button.ToString(), allowed });
        if (!allowed) return;
        if (button==Forms.MouseButtons.Right) await OpenMenu(Forms.Cursor.Position);
        else if (button==Forms.MouseButtons.Left) await Dispatch("open");
    }
    internal async Task OpenMenu(Point point)
    {
        if (disposed || !popup.Ready) return;
        armed=Forms.MouseButtons.None;
        Rebuild();
        string? command = popup.Show(menu.Items, point);
        if (command != null) await Dispatch(command);
    }
    public void Update()
    {
        if (disposed) return; var s = state();
        string text=Tooltip(s);
        if (icon.Text!=text) icon.Text=text;
        var next=icons[Signal(s.Status)];
        if (!ReferenceEquals(icon.Icon,next)) icon.Icon=next;
        if (s.Status != lastStatus && (s.Status is "Reconnecting" or "Proxy conflict" or "ActionRequired" or "WaitingForInternet" or "CaptivePortal") && DateTime.UtcNow - lastNotice > TimeSpan.FromSeconds(30))
        {
            lastNotice=DateTime.UtcNow;
            lastNoticeAction="logs";
            icon.ShowBalloonTip(4000,"Personal VPN · "+s.Status,s.Cause+" · Open Inspector",Forms.ToolTipIcon.Warning);
        }
        lastStatus = s.Status;
    }
    public void ExplainHidden() { lastNoticeAction="open"; icon.ShowBalloonTip(3500, "Personal VPN is in the tray", "The VPN keeps running. Use Disconnect & exit from this menu to quit.", Forms.ToolTipIcon.Info); }
    public void Dispose()
    {
        if (disposed) return; disposed = true; popup.Dispose(); icon.Visible = false; icon.Dispose(); menu.Dispose(); foreach (var image in icons.Values) image.Dispose();
    }
}
