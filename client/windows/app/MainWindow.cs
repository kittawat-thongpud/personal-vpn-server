using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Automation;
using System.Windows.Interop;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Threading;
using Microsoft.Win32;

namespace PersonalVpn;

public sealed partial class MainWindow : Window
{
    private readonly Backend backend = new();
#if PEREGRINE_LAB
    internal Task ObserveLabSession() => backend.AttachAsync(settings);
    internal Button LabButton => connect ?? throw new InvalidOperationException("Home control missing");
    internal string DisplayedStatus => status?.IsVisible==true ? status.Text : "";
    internal async Task EndLabSession()
    {
        timer.Stop();
        await backend.DisposeAsync();
        exiting=true;
        Close();
    }
#endif
    private readonly ServerLatency latency = new();
    private readonly List<(TextBlock Text, LatencyTarget? Target, bool Home)> latencyLabels = new();
    private Settings settings;
    private readonly ContentControl content;
    private readonly TextBlock subtitle;
    private Button backButton = null!;
    private Grid layoutRoot = null!;
    private readonly DispatcherTimer timer = new() { Interval = TimeSpan.FromMilliseconds(500) };
    private string page = "Home";
    private bool dirty, exiting, lastCompactHome;
    private double homeTextScale = 1;
    private bool connectBusy, stopBusy;
    private CancellationTokenSource? connectionRequest;
    private long settingsRevision;
    private readonly bool previewOnly;
    private (ConnectionAction Action, string State)? previewConnection;
    private TextBlock? status, detail, exit, captureDetail;
    private Button? releaseProtection, diagnose, signIn, retryNow;
    private TextBlock? inspectorBadge;
    // The window height includes the title bar. The arranged root is in client DIPs even at high DPI.
    private bool CompactHome => (layoutRoot.ActualHeight > 0 ? layoutRoot.ActualHeight : Height) < 745;
    private Button? connect;
    private TextBox? logText;
    private string lastLogText = "";
    private string lastState = "";
    private TextBlock? draftNotice;
    private TextBlock? uploadRate, downloadRate, uploadTotal, downloadTotal, trafficStatus;
    private TrafficChart? trafficChart;

    public MainWindow(Settings initial, bool autoConnect = false, bool preview = false)
    {
        previewOnly = preview;
        settings = initial;
        Policy.Upgrade(settings);
        settings.SystemProxy = settings.CaptureMode == "Proxy";
        Title = "Personal VPN · Client " + ClientVersion.Current;
        Width = Math.Min(438, SystemParameters.WorkArea.Width - 24); Height = Math.Min(800, SystemParameters.WorkArea.Height - 24);
        MinWidth = Math.Min(380, Width); MinHeight = Math.Min(640, Height);
        WindowStartupLocation = WindowStartupLocation.CenterScreen;
        ApplyPalette();
        FontSize = 14;
        UseLayoutRounding = true; SnapsToDevicePixels = true;
        SourceInitialized += (_, _) => { int dark = settings.LightTheme ? 0 : 1; DwmSetWindowAttribute(new WindowInteropHelper(this).Handle, 20, ref dark, sizeof(int)); };
        if (!Application.Current.Resources.MergedDictionaries.Any(x => x.Source?.OriginalString.Contains("Theme.xaml") == true))
            Application.Current.Resources.MergedDictionaries.Add(new ResourceDictionary { Source = new Uri("/PersonalVPN;component/Theme.xaml", UriKind.Relative) });
        SetResourceReference(FontFamilyProperty, "ClientFont");
        SetResourceReference(ForegroundProperty, "BodyInk");
        if (!previewOnly && Registry.GetValue(@"HKEY_CURRENT_USER\Software\Microsoft\Accessibility", "TextScaleFactor", 100) is int textPercent)
            homeTextScale = Math.Clamp(textPercent / 100.0, 1, 2.25);
        var shell = new Grid { Margin = new Thickness(16, 6, 16, 8), MaxWidth = 460 };
        shell.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        shell.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
        shell.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        var heading = new Grid { Height = 36, Margin = new Thickness(0, 0, 0, 4) };
        heading.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(38) }); heading.ColumnDefinitions.Add(new ColumnDefinition()); heading.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(38) });
        backButton = Action("", () => Navigate(page == "Profiles" ? "Home" : "Settings"));
        backButton.Name = "BackButton";
        AutomationProperties.SetName(backButton, "Back");
        backButton.Content = new System.Windows.Shapes.Path {
            Data = Geometry.Parse("M 11 2 L 4 9 L 11 16"), Width = 12, Height = 18, Stretch = Stretch.Uniform, StrokeThickness = 2,
            StrokeLineJoin = PenLineJoin.Round, StrokeStartLineCap = PenLineCap.Round, StrokeEndLineCap = PenLineCap.Round
        };
        ((System.Windows.Shapes.Path)backButton.Content).SetResourceReference(System.Windows.Shapes.Shape.StrokeProperty, "Link");
        backButton.Padding = backButton.Margin = new Thickness(0);
        backButton.Background = backButton.BorderBrush = Brushes.Transparent;
        heading.Children.Add(backButton);
        subtitle = Text("Home", 21); subtitle.Name = "PageTitle"; subtitle.Margin = new Thickness(0); subtitle.FontWeight = FontWeights.SemiBold; subtitle.VerticalAlignment = VerticalAlignment.Center; subtitle.HorizontalAlignment = HorizontalAlignment.Center;
        Grid.SetColumn(subtitle, 1); heading.Children.Add(subtitle); shell.Children.Add(heading);
        content = new ContentControl { HorizontalContentAlignment = HorizontalAlignment.Stretch, VerticalContentAlignment = VerticalAlignment.Stretch };
        Grid.SetRow(content, 1); shell.Children.Add(content);
        var navigation = new Grid { Margin = new Thickness(0, 4, 0, 0) };
        navigation.Name = "BottomTabs";
        foreach (string name in new[] { "Home", "Settings" })
        {
            int column = navigation.ColumnDefinitions.Count; navigation.ColumnDefinitions.Add(new ColumnDefinition());
            var button = Action(name, () => Navigate(name)); button.Tag = name;
            button.Padding = new Thickness(0);
            button.Margin = new Thickness(3,1,3,1);
            button.FontSize = 14;
            button.Height = 40;
            navigationButtons.Add(name, button);
            Grid.SetColumn(button, column); navigation.Children.Add(button);
        }
        Grid.SetRow(navigation, 2); shell.Children.Add(navigation);
        layoutRoot = new Grid();
        layoutRoot.SetResourceReference(BackgroundProperty, "Canvas");
        layoutRoot.Children.Add(PeregrineBackground());
        layoutRoot.Children.Add(shell);
        Content = layoutRoot;
        timer.Tick += (_, _) => Refresh(); timer.Start();
        Closing += (_, args) =>
        {
            if (exiting) return;
            args.Cancel = true; HideToTray();
        };
        InitializeTray();
        layoutRoot.SizeChanged += (_, _) =>
        {
            if (page != "Home" || lastCompactHome == CompactHome) return;
            bool restorePowerFocus = connect?.IsKeyboardFocusWithin == true;
            Navigate("Home");
            if (restorePowerFocus && connect is { } button)
                Dispatcher.BeginInvoke(DispatcherPriority.Input, new Action(() =>
                {
                    if (ReferenceEquals(connect, button)) button.Focus();
                }));
        };
        IsVisibleChanged += (_, _) => { RefreshLatency(); };
        Closed += (_, _) => latency.Dispose();
        Navigate("Home");
        if (!previewOnly) ContentRendered += async (_, _) =>
        {
            try
            {
                await backend.AttachAsync(settings);
                if (autoConnect && !backend.Running) await ConnectSelected();
                Refresh();
            }
            catch (Exception error) { ShowError(error); }
        };
    }
    [DllImport("dwmapi.dll")] private static extern int DwmSetWindowAttribute(IntPtr window, int attribute, ref int value, int size);
    private async Task ConnectSelected(bool reclaimProxy = false)
    {
        if (previewOnly) throw new InvalidOperationException("Layout preview cannot connect or change system proxy settings.");
        if (connectBusy || stopBusy || quitInProgress) return;
        if (!reclaimProxy) CaptureCapabilities.EnsureAvailable(settings.CaptureMode);
        long requestedRevision = settingsRevision;
        using var request = new CancellationTokenSource();
        connectionRequest = request;
        connectBusy = true;
        try
        {
            Refresh();
            if (reclaimProxy) await backend.ReclaimProxyAsync(request.Token);
            else
            {
                settings.SystemProxy = settings.CaptureMode == "Proxy";
                Store.Save(settings);
                var proposal=settings.Snapshot();
                try { await backend.ConnectAsync(proposal, request.Token); }
                catch (ReconfigurationRequiredException) when (backend.Running)
                {
                    // The service only permits a proven, additive live lock.
                    // Never translate an arbitrary rejection into a protection gap.
                    if (request.IsCancellationRequested || requestedRevision!=settingsRevision) return;
                    var answer=MessageBox.Show(this,
                        "Disconnect and reconnect with the new rules?\n\nDisconnect releases the current VPN and Tunnel Only locks. Apps may use the regular network until protection resumes.\n\nChoose No to keep the current connection and leave changes pending.",
                        "Disconnect and apply changes",MessageBoxButton.YesNo,MessageBoxImage.Warning,MessageBoxResult.No);
                    if(answer!=MessageBoxResult.Yes || requestedRevision!=settingsRevision || request.IsCancellationRequested) return;
                    backend.Log.Add("INFO","backend.inspector.policy","trigger=explicit_user reason=ApplyReconnect");
                    await backend.StopAsync();
                    request.Token.ThrowIfCancellationRequested();
                    await backend.ConnectAsync(proposal,request.Token);
                }
                dirty = requestedRevision != settingsRevision;
            }
        }
        catch (AppRuleFailure failure) when (requestedRevision==settingsRevision && !request.IsCancellationRequested)
        {
            appFilter="All";
            pendingRuleFailure=failure;
            Navigate("AppTunnel");
            throw;
        }
        catch (OperationCanceledException) when (request.IsCancellationRequested) { }
        finally { connectionRequest = null; connectBusy = false; Refresh(); }
    }
    private static TextBlock Text(string value, double size = 14, string color = "Body") => new()
    {
        Text = value, FontSize = size, Foreground = Color(color), TextWrapping = TextWrapping.Wrap,
        Margin = new Thickness(0, 3, 0, 5)
    };
    private static Border Card(UIElement child) => new()
    {
        Background = Color("Card"), BorderBrush = Color("Edge"), BorderThickness = new Thickness(1),
        CornerRadius = new CornerRadius(18), Padding = new Thickness(14, 10, 14, 10), Margin = new Thickness(0, 0, 0, 10), Child = child
    };
    private Button Action(string name, Action action)
    {
        var button = new Button { Content = name };
        button.Click += (_, _) => { try { action(); } catch (Exception error) { ShowError(error); } };
        return button;
    }
    private Button AsyncAction(string name, Func<Task> action)
    {
        var button = new Button { Content = name };
        button.Click += async (_, _) =>
        {
            button.IsEnabled = false;
            try { await action(); } catch (Exception error) { ShowError(error); }
            finally { button.IsEnabled = true; }
        };
        return button;
    }
    private void ShowError(Exception error)
    {
        if (quitInProgress) return;
        MessageBox.Show(this, error is InvalidOperationException or InvalidDataException ? error.Message : "Operation failed (" + error.GetType().Name + "). Check profile format and permissions.",
            "Personal VPN", MessageBoxButton.OK, MessageBoxImage.Warning);
    }
    private void Changed(bool affectsConnection = true)
    {
        if (affectsConnection) settingsRevision++;
        if (previewOnly) return;
        Store.Save(settings); dirty = backend.Running && (dirty || affectsConnection); Refresh();
    }
    private StackPanel Stack() => new() { Orientation = Orientation.Vertical };
    private void Navigate(string target)
    {
        if (target == "AppTunnel" && settings.CaptureMode != "TUN" && !previewOnly) return;
        CloseSheet(); latencyLabels.Clear();
        proxyChoice = tunChoice = null;
        activeHeader=activeInfo=null;
        page = target; subtitle.Text = target switch { "Profiles" => "Server profiles", "VpnConfig" => "VPN configure", "AppTunnel" => "App Tunnel", "SiteTunnel" => "Site Tunnel", "Diagnostics" => "Inspector", _ => target }; status = detail = exit = draftNotice = captureDetail = null; connect = null; releaseProtection = diagnose = signIn = retryNow = null; inspectorBadge = null; logText = null; lastLogText = "";
        backButton.Visibility = target is "Home" or "Settings" ? Visibility.Hidden : Visibility.Visible;
        string selectedPage = target is "Home" or "Profiles" ? "Home" : "Settings";
        foreach (var entry in navigationButtons)
        {
            var selected = entry.Key == selectedPage;
            entry.Value.Background = Color(selected ? "Selected" : "Card");
            entry.Value.Foreground = Color(selected ? "Body" : "Secondary");
            entry.Value.FontWeight = selected ? FontWeights.Bold : FontWeights.Normal;
        }
        subtitle.Foreground = Color("Body");
        uploadRate = downloadRate = uploadTotal = downloadTotal = trafficStatus = null; trafficChart = null;
        if (target == "Diagnostics") { BuildLogs(); Refresh(); return; }
        content.Content = target switch { "Home" => MobileHome(), "Profiles" => Profiles(), "Settings" => SettingsPage(), "AppTunnel" => TunnelEditor(true), "SiteTunnel" => TunnelEditor(false), _ => ProtocolPage() };
        Refresh();
    }
    private UIElement TrafficPanel(bool compact = false)
    {
        var panel = Stack(); if (!compact) panel.Children.Add(Text("TUNNEL TRAFFIC", 10, "Secondary"));
        static Viewbox TrafficLine(TextBlock label)
        {
            var slot = HomeLine(label);
            slot.HorizontalAlignment = HorizontalAlignment.Left;
            return slot;
        }
        var values = new Grid(); values.ColumnDefinitions.Add(new ColumnDefinition()); values.ColumnDefinitions.Add(new ColumnDefinition());
        var tx = Stack(); uploadRate = Text("↑ 0 B/s", 19, "Safe"); tx.Children.Add(TrafficLine(uploadRate)); uploadTotal = Text("0 B sent", 10, "Secondary"); tx.Children.Add(TrafficLine(uploadTotal)); values.Children.Add(tx);
        var rx = Stack(); downloadRate = Text("↓ 0 B/s", 19, "Link"); rx.Children.Add(TrafficLine(downloadRate)); downloadTotal = Text("0 B received", 10, "Secondary"); rx.Children.Add(TrafficLine(downloadTotal)); Grid.SetColumn(rx, 1); values.Children.Add(rx); panel.Children.Add(values);
        foreach(var number in new[]{ uploadRate,downloadRate,uploadTotal,downloadTotal })
            System.Windows.Documents.Typography.SetNumeralAlignment(number,FontNumeralAlignment.Tabular);
        if (compact) { uploadRate.FontSize = downloadRate.FontSize = 17; uploadTotal.Margin = downloadTotal.Margin = new Thickness(0, 0, 0, 3); }
        trafficChart = new TrafficChart { Height = compact ? 62 : 82, HorizontalAlignment = HorizontalAlignment.Stretch, ToolTip = "Last 60 seconds · shared upload/download scale · tunnel payload, including health checks" };
        foreach (var sample in backend.Traffic.History) trafficChart.Sample(sample);
        panel.Children.Add(trafficChart); trafficStatus = Text("Session totals", 10, "Secondary"); trafficStatus.Visibility = compact ? Visibility.Collapsed : Visibility.Visible; panel.Children.Add(trafficStatus); var card = Card(panel); card.Margin = new Thickness(0); card.Padding = compact ? new Thickness(12, 6, 12, 6) : new Thickness(14, 9, 14, 9); return card;
    }
    private static string Country(string code) => code switch { "JP" => "◉ JP", "SG" => "◒ SG", "US" => "★ US", "KR" => "◉ KR", "TH" => "▰ TH", _ => "◎ " + code };
    private UIElement Profiles()
    {
        var body = PageRows(Auto, Star); var header = Stack();
        var tools = new Grid(); tools.ColumnDefinitions.Add(new ColumnDefinition()); tools.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
        tools.Children.Add(Action("+  Import profile", Import)); var refresh = Action("↻", () => { if(CanMeasureLatency) latency.Refresh(); }); refresh.ToolTip = "Refresh selected endpoint latency"; refresh.MinWidth = 44; Grid.SetColumn(refresh,1); tools.Children.Add(refresh); header.Children.Add(tools);
        header.Children.Add(Text("Import a device profile folder. Credentials stay encrypted on this Windows account.", 12, "Secondary")); Put(body, header, 0);
        var list = Stack();
        foreach (var profile in settings.Profiles.ToArray())
        {
            var row = Stack(); var heading = new Grid(); heading.ColumnDefinitions.Add(new ColumnDefinition()); heading.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            var profileLabel = Text(Country(profile.Country) + "    " + profile.Name.ReplaceLineEndings(" ") + (settings.SelectedId == profile.Id ? "   ✓" : ""), 15);
            profileLabel.TextWrapping = TextWrapping.NoWrap;
            profileLabel.TextTrimming = TextTrimming.CharacterEllipsis;
            profileLabel.ToolTip = profileLabel.Text;
            heading.Children.Add(profileLabel);
            var measured = LatencyLabel(profile); Grid.SetColumn(measured,1); heading.Children.Add(measured); row.Children.Add(heading);
            row.Children.Add(Text(profile.Endpoint, 12, "Secondary")); var actions = new WrapPanel();
            actions.Children.Add(Action("Select", () => { settings.SelectedId = profile.Id; Changed(); Navigate("Home"); }));
            actions.Children.Add(Action("Edit", () => EditProfile(profile)));
            actions.Children.Add(AsyncAction("Delete", async () =>
            {
                bool active = backend.Active?.SelectedId == profile.Id;
                if (MessageBox.Show(this, active ? "Disconnect and delete this active profile?" : "Delete this profile?", "Server profile", MessageBoxButton.YesNo) != MessageBoxResult.Yes) return;
                if (active) await backend.StopAsync();
                settings.Profiles.Remove(profile);
                if (settings.SelectedId == profile.Id) settings.SelectedId = settings.Profiles.FirstOrDefault()?.Id;
                Changed(); Navigate("Profiles");
            })); row.Children.Add(actions); list.Children.Add(Card(row));
        }
        Put(body, Card(WidgetScroll(list)), 1);
        return body;
    }
    private void Import()
    {
        var picker = new OpenFolderDialog { Title = "Select exported Windows profile folder" };
        if (picker.ShowDialog(this) != true) return;
        var profile = Store.Import(picker.FolderName); settings.Profiles.Add(profile); settings.SelectedId = profile.Id;
        Changed(); EditProfile(profile); Navigate("Profiles");
    }
    private void EditProfile(ServerProfile profile)
    {
        var panel = Stack(); panel.Children.Add(Text("Server name"));
        var name = new TextBox { Text = profile.Name, MaxLength = 80 }; panel.Children.Add(name); panel.Children.Add(Text("Country icon"));
        var country = Combo(new[] { "JP", "SG", "KR", "US", "HK", "TW", "TH", "GB", "DE", "FR", "NL", "AU", "Other" }, profile.Country, _ => { }); panel.Children.Add(country);
        panel.Children.Add(Action("Save", () =>
        {
            if (string.IsNullOrWhiteSpace(name.Text)) return;
            profile.Name = name.Text.Trim(); profile.Country = country.SelectedItem.ToString()!; Changed(); CloseSheet(); Navigate("Profiles");
        })); ShowSheet("Edit server", panel);
    }
    private ComboBox Combo(IEnumerable<string> values, string selected, Action<string> change)
    {
        var box = new ComboBox { ItemsSource = values, SelectedItem = selected, MinWidth = 125 };
        box.SelectionChanged += (_, _) => { if (box.SelectedItem is string value) { try { change(value); } catch (Exception error) { ShowError(error); } } };
        return box;
    }
    private async Task ConfirmDiagnosis()
    {
        if(!backend.Running || previewOnly) return;
        if(MessageBox.Show(this,"Cloudflare will see your real IP address. Send one HTTPS and one unencrypted HTTP request to 1.1.1.1 outside the VPN? Your VPN rules stay in place. Check the results in Inspector.",
            "Check physical network once",MessageBoxButton.YesNo,MessageBoxImage.Warning,MessageBoxResult.No)!=MessageBoxResult.Yes) return;
        await backend.DiagnoseOnce();
    }
    private string logFilter = "All";
    private TextBlock? activeHeader, activeInfo;
    private TextBlock? appliedLine;
    private TextBlock? stageLine;
    private Grid? stageBar;
    private string? lastStage;
    private void DrawStages(LogEntry? trace)
    {
        if(stageBar==null || stageLine==null) return;
        string value=trace==null ? "" : InspectorExport.Redact(trace).Message;
        if(lastStage==value) return;
        lastStage=value;
        var values=new List<(string Name,int Ms)>();
        foreach(var stage in new[]{"dns","dial","tls","ttfb","body"})
        {
            var field=value.Split(' ').FirstOrDefault(x=>x.StartsWith(stage+"_ms=",StringComparison.Ordinal));
            if(field!=null && int.TryParse(field.Split('=')[1],out int ms)) values.Add((stage.ToUpperInvariant(),ms));
        }
        stageLine.Text=values.Count==0?"No stage timings yet":string.Join("   ",values.Select(v=>$"{v.Name} {v.Ms} ms"));
        stageBar.Children.Clear();
        stageBar.ColumnDefinitions.Clear();
        string[] colors={"Secondary","Link","Safe","Caution","Bad"};
        for(int i=0;i<values.Count;i++)
        {
            var v=values[i];
            stageBar.ColumnDefinitions.Add(new ColumnDefinition{Width=new GridLength(Math.Max(1,v.Ms),GridUnitType.Star)});
            var segment=new Border{Background=Color(colors[i]),CornerRadius=new CornerRadius(3),Margin=new Thickness(1,0,1,0),ToolTip=$"{v.Name} {v.Ms} ms"};
            Grid.SetColumn(segment,i);stageBar.Children.Add(segment);
        }
    }
    private static string PreviewCause(string state) => state switch
    {
        "WaitingForNetwork" => "No physical network available",
        "CaptivePortal" => "Sign in to Wi-Fi",
        "ProxyConflict" => "System proxy changed outside Personal VPN",
        "Disconnecting" => "Removing the tunnel",
        "Error" => "Cannot verify service protection",
        "WaitingForInternet" => "Network connected, waiting for Internet",
        "Reconnecting" => "Server check failed · retry in 10s",
        "Degraded" => "Last check failed · outbound TLS",
        "Paused" => "Cancelled · protection retained",
        "ActionRequired" => "Enter a server IP in Profiles",
        "Connected" => "VPN exit verified",
        "Connecting" => "Opening the tunnel",
        "Verifying" => "Confirming the VPN exit",
        _ => "Ready to connect"
    };
    private void BuildLogs()
    {
        var grid = new Grid(); grid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto }); grid.RowDefinitions.Add(new RowDefinition());
        var toolbar = Stack();
        appliedLine = Text("", 12);
        stageLine = Text("", 12, "Secondary");
        toolbar.Children.Add(appliedLine);
        toolbar.Children.Add(stageLine);
        lastStage=null;
        stageBar=new Grid{Height=6,Margin=new Thickness(0,0,0,6)};
        toolbar.Children.Add(stageBar);
        toolbar.Children.Add(Combo(new[] { "All", "Health", "Routing", "State" }, logFilter,
            value => { logFilter = value; Refresh(); }));
        var tools = new DockPanel { Margin = new Thickness(0, 6, 0, 6) };
        var clear = Action("Clear", ClearSessionLogs); tools.Children.Add(clear);
        tools.Children.Add(Action("Export", ExportSessionLogs));
        diagnose=AsyncAction("Diagnose",ConfirmDiagnosis);
        tools.Children.Add(diagnose); toolbar.Children.Add(tools); grid.Children.Add(toolbar);
        logText = new TextBox { IsReadOnly = true, FontFamily = new FontFamily("Cascadia Mono,Consolas"), FontSize = 12, TextWrapping = TextWrapping.Wrap, VerticalScrollBarVisibility = ScrollBarVisibility.Auto, HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled, AcceptsReturn = true, MinHeight = 0 };
        Grid.SetRow(logText, 1); grid.Children.Add(logText); content.Content = grid;
        var initialView = logText;
        Dispatcher.BeginInvoke(DispatcherPriority.Loaded, new Action(() =>
        {
            if (logText == initialView) initialView.ScrollToEnd();
        }));
    }
    private void RefreshLatency()
    {
        if (previewOnly) return;
        latency.Select(backend.AppliedProfile ?? settings.Profiles.FirstOrDefault(p=>p.Id==settings.SelectedId),
                       backend.AppliedProtocol ?? settings.Protocol);
        latency.Tick(CanMeasureLatency);
    }
    private void Refresh()
    {
        if (exiting || quitInProgress) return;
        if (exitRequest?.WaitOne(0) == true) { _ = QuitApplication(); return; }
        if (showRequest?.WaitOne(0) == true) { RestoreFromTray(); return; }
        tray?.Update(); RefreshCaptureChoices();
        RefreshLatency();
        foreach (var label in latencyLabels) { var measured = CanMeasureLatency ? latency.Get(label.Home ? latency.Selected : label.Target) : new LatencyResult(); label.Text.Text = measured.Label; label.Text.ToolTip = measured.Detail; }
        if ((!IsVisible || WindowState == WindowState.Minimized) && !previewOnly) return;
        var action = previewConnection?.Action ?? PrimaryConnectionAction();
        string state = previewConnection?.State ?? backend.State;
        bool danger = state is "Error" or "ActionRequired" or "Failed";
        bool attention = state is "Degraded" or "WaitingForNetwork" or "Waiting for network" or "WaitingForInternet"
            or "CaptivePortal" or "ProxyConflict" or "Proxy conflict";
        if (inspectorBadge != null)
        {
            inspectorBadge.Visibility = danger || attention ? Visibility.Visible : Visibility.Collapsed;
            inspectorBadge.Foreground = Color(danger ? "Bad" : "Caution");
            AutomationProperties.SetName(inspectorBadge, danger ? "Error" : "Warning");
        }
        if (status != null)
        {
            // Live OS-event validation observes this exact headline. Keep human explanations in CauseText.
            status.Text = action == ConnectionAction.Stopping ? "Stopping…" : connectBusy && state == "Disconnected" ? "Connecting" : state;
            status.Foreground = Color(state switch
            {
                "Connected" => "Safe",
                "Error" or "ActionRequired" => "Bad",
                _ when attention => "Caution",
                "Paused" or "Disconnected" => "Secondary",
                _ => "Link"
            });
        }
        if (detail != null)
        {
            detail.Text = (previewConnection == null ? backend.Caption : PreviewCause(state)) switch
            {
                "Confirming the VPN exit" => "Checking the VPN exit",
                "Ready to connect" when connectBusy => "Opening the tunnel",
                var caption => caption
            };
            detail.Text = detail.Text.ReplaceLineEndings(" ");
            detail.ToolTip = detail.Text;
            detail.Visibility = Visibility.Visible;
        }
        if(signIn!=null) signIn.Visibility=state=="CaptivePortal" ? Visibility.Visible : Visibility.Collapsed;
        if (status != null) status.ToolTip = backend.Detail;
        bool checkPath = attention || danger || state is "Paused" or "Reconnecting";
        if (retryNow != null)
            retryNow.Visibility = state == "Reconnecting" && backend.RetryDue.HasValue ? Visibility.Visible : Visibility.Collapsed;
        if(diagnose!=null)
        {
            diagnose.IsEnabled=backend.Running && !previewOnly;
            diagnose.Visibility=page=="Diagnostics" || (checkPath && (backend.Running || previewOnly)) ? Visibility.Visible : Visibility.Collapsed;
        }
        if(activeHeader!=null && activeInfo!=null)
        {
            var current=backend.AppliedProfile;
            var selected=current??settings.Profiles.FirstOrDefault(p=>p.Id==settings.SelectedId);
            activeHeader.Text=(selected?.Name??"Add your server").ReplaceLineEndings(" ");
            activeHeader.ToolTip=activeHeader.Text;
            activeInfo.Text = selected == null ? "Import a device profile" : "Server profiles";
            activeInfo.ToolTip=state=="Connected" ? activeInfo.Text+" · Exit IP "+backend.ExitIp : activeInfo.Text;
        }
        bool paused=state=="Paused";
        if (exit != null)
        {
            exit.Text = state == "Connected" ? "Exit IP: " + backend.ExitIp : "Exit IP: —";
            exit.Foreground = Color(state == "Connected" ? "Safe" : "Secondary");
        }
        if (releaseProtection != null)
        {
            releaseProtection.Visibility=paused || action==ConnectionAction.Apply ? Visibility.Visible : Visibility.Collapsed;
            releaseProtection.IsEnabled=!stopBusy && !connectBusy;
        }
        if (captureDetail != null)
            captureDetail.Text = !backend.Running ? settings.CaptureMode : backend.CaptureStatus switch
            {
                "System proxy" => "Proxy",
                "TUN · 0 locked apps" => "TUN · Fail-Closed",
                var caption => caption.Replace(" locked apps", " locked")
            };
        if (uploadRate != null)
        {
            var sample = backend.Traffic.Snapshot;
            uploadRate.Text = state == "Connected" && sample.Available ? "↑ " + TrafficMeter.Format(sample.UploadRate) + "/s" : "↑ —";
            downloadRate!.Text = state == "Connected" && sample.Available ? "↓ " + TrafficMeter.Format(sample.DownloadRate) + "/s" : "↓ —";
            uploadTotal!.Text = TrafficMeter.Format(sample.Upload) + " sent"; downloadTotal!.Text = TrafficMeter.Format(sample.Download) + " received";
            trafficStatus!.Text = state == "Connected" && sample.Available ? "Live · last 60s · this connection" : backend.Running ? "Counters unavailable" : "Session totals · connect to see traffic";
            if (trafficChart != null)
            {
                trafficChart.Opacity = state == "Connected" ? 1 : .4;
                trafficChart.Sample(sample);
            }
        }
        if (connect != null)
        {
            // Cancel remains the primary action on some warning states. Colour the state, not its action.
            string tint = danger ? "PowerError" : attention ? "PowerAttention" : state switch
            {
                "Connected" => "PowerConnected",
                "Connecting" or "Preparing" or "Verifying" or "Reconnecting" or "Disconnecting" => "PowerPending",
                _ when connectBusy || action == ConnectionAction.Stopping => "PowerPending",
                _ => "PowerReady"
            };
            if (connect.Tag as string != tint)
            {
                connect.SetResourceReference(BackgroundProperty, tint);
                connect.SetResourceReference(BorderBrushProperty, tint);
                connect.SetResourceReference(ForegroundProperty, tint == "PowerPending" ? "PowerPendingInk" : "PowerInk");
                connect.Tag = tint;
            }
            var label = ConnectionActions.Label(action);
            if (!Equals(connect.Content, label))
            {
                connect.Content = label;
                AutomationProperties.SetName(connect, label);
            }
            connect.IsEnabled = ConnectionActions.Enabled(action, settings.Profiles.Count > 0);
        }
        if (draftNotice != null)
        {
            bool applying = action == ConnectionAction.Apply || (dirty && backend.Running);
            draftNotice.Text = "Settings changed · reconnect to apply";
            draftNotice.Visibility = applying ? Visibility.Visible : Visibility.Collapsed;
        }
        if (page == "Diagnostics" && logText != null)
        {
            var all = backend.Log.Snapshot();
            var active = backend.Active;
            appliedLine!.Text = active == null ? backend.Caption :
                $"{active.Protocol} · {backend.CaptureStatus} · {backend.Caption}";
            var trace = all.LastOrDefault(x => x.Event == "backend.health.trace");
            DrawStages(trace);
            var records = all.Where(x => logFilter switch
            {
                "Health" => x.Event.StartsWith("backend.health") || x.Event.StartsWith("backend.diagnose"),
                "Routing" => x.Event.StartsWith("backend.inspector"),
                "State" => x.Event.StartsWith("state."),
                _ => true
            });
            string next = string.Join(Environment.NewLine, records.Select(x => $"{x.Time:HH:mm:ss}  {x.Level}  {x.Event}\n{x.Message}"));
            if (next != lastLogText)
            {
                double offset = logText.VerticalOffset;
                if (lastLogText.Length != 0 && next.StartsWith(lastLogText + Environment.NewLine, StringComparison.Ordinal))
                    logText.AppendText(next[lastLogText.Length..]);
                else
                    logText.Text = next;
                lastLogText = next;
                logText.ScrollToVerticalOffset(offset);
            }
        }
        if (backend.State != lastState) { lastState = backend.State; Title = "Personal VPN · " + lastState; }
    }
}
