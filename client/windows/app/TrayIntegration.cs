using System;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media.Imaging;
using Microsoft.Win32;

namespace PersonalVpn;

public sealed partial class MainWindow
{
    private TrayHost? tray;
    private EventWaitHandle? showRequest;
    private EventWaitHandle? exitRequest;
    private bool quitInProgress, hideNoticeShown;
    private void InitializeTray()
    {
        Icon = BitmapFrame.Create(new Uri("pack://application:,,,/PersonalVPN;component/Assets/personal-vpn.ico", UriKind.Absolute));
        ShowInTaskbar = true;
        if (previewOnly) return;
        showRequest = new EventWaitHandle(false, EventResetMode.AutoReset, ShowEventName);
        exitRequest = new EventWaitHandle(false, EventResetMode.AutoReset, ExitEventName);
        tray = new TrayHost(TraySnapshot, TrayAction, exception => { RestoreFromTray(); ShowError(exception); });
        Closed += (_, _) => { tray?.Dispose(); showRequest?.Dispose(); exitRequest?.Dispose(); };
    }
    internal static string ShowEventName => @"Local\PersonalVPN-Show-" + Environment.UserName;
    internal static string ExitEventName => @"Local\PersonalVPN-Exit-" + Environment.UserName;
    internal static bool NotifyExistingWindow()
    {
        try { using var signal = EventWaitHandle.OpenExisting(ShowEventName); return signal.Set(); }
        catch (WaitHandleCannotBeOpenedException) { return false; }
        catch (UnauthorizedAccessException) { return false; }
    }
    private TrayState TraySnapshot()
    {
        var profile = settings.Profiles.FirstOrDefault(x => x.Id == settings.SelectedId);
        var applied = backend.Active ?? settings;
        return new(backend.State, applied.Protocol, applied.CaptureMode, backend.Running, connectBusy,
            dirty, IsVisible, backend.ExitIp, profile?.Xray != null, profile?.Hysteria != null,
            settings.Profiles.Select(x => new TrayProfile(x.Id, x.Name, x.Id == settings.SelectedId)).ToArray(), stopBusy || quitInProgress, backend.Caption,
            backend.State=="Reconnecting" && backend.RetryDue.HasValue, settings.Apps.Mode!="Disabled" && settings.Apps.Entries.Any(e=>e.Action=="TunnelOnly"));
    }
    private void RestoreFromTray()
    {
        if (quitInProgress) return;
        ShowInTaskbar = true;
        Show(); if (WindowState == WindowState.Minimized) WindowState = WindowState.Normal;
        Activate(); Refresh();
    }
    private void HideToTray()
    {
        Hide(); ShowInTaskbar = false;
        if (!hideNoticeShown && !previewOnly) { hideNoticeShown = true; tray?.ExplainHidden(); }
    }
    private ConnectionAction PrimaryConnectionAction() =>
        ConnectionActions.Current(backend.State, backend.Running, connectBusy, stopBusy, dirty);

    private async Task ReleaseProtection()
    {
        if (previewOnly || quitInProgress || stopBusy || connectBusy || !backend.Running) return;
        stopBusy=true;
        try { Refresh(); await backend.StopAsync(); }
        finally { stopBusy=false; Refresh(); }
    }

    private async Task ToggleConnection()
    {
        if (quitInProgress) return;
#if PEREGRINE_LAB
        // Only a real attached session may drive Cancel from the isolated UI harness.
        if (previewOnly && (!backend.Running || PrimaryConnectionAction() != ConnectionAction.Cancel)) return;
#else
        if (previewOnly) return;
#endif
        switch (PrimaryConnectionAction())
        {
            case ConnectionAction.Cancel:
            case ConnectionAction.Disconnect:
                bool pause = PrimaryConnectionAction() == ConnectionAction.Cancel;
                stopBusy = true;
                try
                {
                    connectionRequest?.Cancel();
                    Refresh();
                    if (pause) await backend.CancelAsync(); else await backend.StopAsync();
                }
                finally { stopBusy = false; Refresh(); }
                break;
            case ConnectionAction.Retry:
                await backend.RetryAsync();
                Refresh();
                break;
            case ConnectionAction.Connect:
            case ConnectionAction.Apply:
                await ConnectSelected();
                break;
            case ConnectionAction.ReclaimProxy:
                await ConnectSelected(reclaimProxy: true);
                break;
        }
    }
    private async Task TrayAction(string command)
    {
        if (quitInProgress) return;
        if (command == "exit") { await QuitApplication(); return; }
        if (command == "open") { RestoreFromTray(); return; }
        if (command == "hide") { HideToTray(); return; }
        if (command == "clear-logs") { ClearSessionLogs(); return; }
        if (command == "copy-exit") { if (backend.ExitIp != "—") Clipboard.SetText(backend.ExitIp); return; }
        if (command=="release" && (backend.State=="Paused" || PrimaryConnectionAction()==ConnectionAction.Apply)) { await ReleaseProtection(); return; }
        if (command == "retry-now" && backend.State=="Reconnecting" && backend.RetryDue.HasValue)
        {
            await backend.RetryAsync();
            Refresh();
            return;
        }
        if (command == "connect") { await ToggleConnection(); return; }
        if (command == "reconnect")
        {
            if (backend.Running && PrimaryConnectionAction() is not (ConnectionAction.Cancel or ConnectionAction.Stopping)) await ConnectSelected();
            return;
        }
        RestoreFromTray();
        if (command == "settings") Navigate("Settings");
        else if (command == "logs") Navigate("Diagnostics");
        else if (command == "export-logs") ExportSessionLogs();
        else if (command == "profiles") Navigate("Profiles");
        else if (command.StartsWith("mode:", StringComparison.Ordinal)) { Navigate("Home"); RequestCaptureMode(command[5..]); }
        else if (command.StartsWith("profile:", StringComparison.Ordinal))
        {
            if (connectBusy || stopBusy) return; string id = command[8..];
            if (settings.Profiles.Any(x => x.Id == id) && id != settings.SelectedId) { settings.SelectedId = id; Changed(); Navigate("Home"); }
        }
        else if (command.StartsWith("protocol:", StringComparison.Ordinal))
        {
            await SelectProtocol(command[9..]);
        }
    }
    private void ClearSessionLogs()
    {
        backend.Log.Clear(); lastLogText = ""; if (logText != null) logText.Text = ""; Refresh();
    }
    private void ExportSessionLogs()
    {
        var picker = new SaveFileDialog { FileName = "personal-vpn-session.json", Filter = "JSON|*.json" };
        if (picker.ShowDialog(this) == true) File.WriteAllText(picker.FileName, JsonSerializer.Serialize(backend.Log.Snapshot().Select(InspectorExport.Redact), Store.JsonOptions));
    }
    internal bool HiddenCloseForTest()
    {
        if (!previewOnly) throw new InvalidOperationException("Preview only.");
        int count = backend.Log.Snapshot().Length;
        ShowInTaskbar = true; Close();
        bool hidden = !IsVisible && !ShowInTaskbar && !exiting;
        RestoreFromTray();
        bool restored = IsVisible && ShowInTaskbar;
        WindowState = WindowState.Minimized;
        bool minimized = IsVisible && ShowInTaskbar;
        WindowState = WindowState.Normal;
        ShowInTaskbar = false; // Keep the isolated offscreen preview out of CI's taskbar.
        return hidden && restored && minimized && count == backend.Log.Snapshot().Length;
    }
    private async Task QuitApplication()
    {
        if (quitInProgress) return; quitInProgress = true; IsEnabled = false; timer.Stop(); tray?.Update();
        connectionRequest?.Cancel();
        try { await backend.DisposeAsync(); }
        finally { exiting = true; tray?.Dispose(); showRequest?.Dispose(); exitRequest?.Dispose(); Close(); }
    }
}
