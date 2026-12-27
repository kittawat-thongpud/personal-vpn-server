using System;
using System.Collections.Generic;
using System.IO;
using System.Threading;
using System.Linq;
using System.Net;
using System.Text.Json.Nodes;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using Microsoft.Win32;

namespace PersonalVpn;

public sealed partial class MainWindow
{
    private static Grid PageRows(params GridLength[] heights)
    {
        var grid = new Grid(); foreach (var height in heights) grid.RowDefinitions.Add(new RowDefinition { Height = height }); return grid;
    }
    private static readonly GridLength Auto = GridLength.Auto, Star = new(1, GridUnitType.Star);
    private static void Put(Grid grid, UIElement element, int row) { Grid.SetRow(element, row); grid.Children.Add(element); }
    private static ScrollViewer WidgetScroll(UIElement child) => new() { Style = (Style)Application.Current.FindResource(typeof(ScrollViewer)), Content = child, VerticalScrollBarVisibility = ScrollBarVisibility.Auto, HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled, PanningMode = PanningMode.VerticalOnly };
    private static readonly string[] ModeLabels = { "Tunnel by default", "Bypass by default", "Block by default", "Rules off · tunnel all" };
    private static readonly string[] ModeValues = { "Tunnel", "Bypass", "Block", "Disabled" };
    private static string ModeName(string mode) => ModeLabels[Math.Max(0, Array.IndexOf(ModeValues, mode))];
    // Each slot may shrink its own text, never the surrounding page or hit target.
    private static Viewbox HomeLine(TextBlock label, double maxHeight = double.PositiveInfinity)
    {
        label.TextWrapping = TextWrapping.NoWrap;
        return new Viewbox { Child = label, MaxHeight = maxHeight, Stretch = Stretch.Uniform, StretchDirection = StretchDirection.DownOnly };
    }

    private UIElement MobileHome()
    {
        bool compact = lastCompactHome = CompactHome;
        var body = PageRows(Auto, Auto, Star, Auto);
        var displayed = backend.Active ?? settings;
        var profile = displayed.Profiles.FirstOrDefault(x => x.Id == displayed.SelectedId);
        var card = new Grid(); card.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(42) }); card.ColumnDefinitions.Add(new ColumnDefinition()); card.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto }); card.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(18) });
        var flag = new Border { Width = 32, Height = 32, CornerRadius = new CornerRadius(16), Background = Color("#F4F7FB"), VerticalAlignment = VerticalAlignment.Center };
        flag.Child = profile?.Country == "JP" ? new System.Windows.Shapes.Ellipse { Width = 15, Height = 15, Fill = Color("#CC2944") } : new TextBlock { Text = profile?.Country ?? "+", Foreground = Color("#23334C"), HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center, FontWeight = FontWeights.Bold };
        card.Children.Add(flag);
        var labels = Stack(); var name = Text(profile?.Name ?? "Add your server", 14); name.Name = "ProfileName"; name.TextWrapping = TextWrapping.NoWrap; name.TextTrimming = TextTrimming.CharacterEllipsis; labels.Children.Add(name);
        var endpointLabel = Text("Server profiles", 11, "Secondary"); endpointLabel.TextWrapping = TextWrapping.NoWrap; endpointLabel.TextTrimming = TextTrimming.CharacterEllipsis;
        labels.Children.Add(endpointLabel); Grid.SetColumn(labels, 1); card.Children.Add(labels);
        name.Margin = new Thickness(0);
        endpointLabel.Name = "ProfileDetail";
        endpointLabel.Margin = new Thickness(0, 1, 0, 0);
        activeHeader=name; activeInfo=endpointLabel;
        if (profile != null) { var measured = LatencyLabel(profile,home:true); Grid.SetColumn(measured,2); card.Children.Add(measured); }
        var arrow = Text("›", 24, "Link"); arrow.TextWrapping = TextWrapping.NoWrap; arrow.VerticalAlignment = VerticalAlignment.Center; Grid.SetColumn(arrow, 3); card.Children.Add(arrow);
        var server = Action("", () => Navigate("Profiles")); server.Content = card; server.HorizontalContentAlignment = HorizontalAlignment.Stretch; server.Name = "ServerCard"; server.Height = compact ? 54 : 75; if (compact) server.Padding = new Thickness(12,6,12,6); server.Margin = new Thickness(0, 0, 0, compact ? 4 : 8); Put(body, server, 0);
        // Keep room for the cause, recovery controls and graph in a short viewport.
        var capture = new Grid();
        if (compact)
        {
            capture.ColumnDefinitions.Add(new ColumnDefinition());
            capture.ColumnDefinitions.Add(new ColumnDefinition());
        }
        else
        {
            capture.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            capture.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        }
        capture.Children.Add(CaptureSelector());
        var protocols = new[] { "REALITY", "Hysteria 2" }.Where(name => name == settings.Protocol ||
            (name == "REALITY" ? profile?.Xray != null : profile?.Hysteria != null));
        var protocol = Combo(protocols, settings.Protocol, async value =>
        {
            try { await SelectProtocol(value); }
            catch (Exception error) { ShowError(error); }
            finally { if (page == "Home") Navigate("Home"); }
        });
        protocol.Name = "HomeProtocol";
        if (compact) Grid.SetColumn(protocol, 1);
        else Grid.SetRow(protocol, 1);
        protocol.Margin = compact ? new Thickness(6, 2, 0, 2) : new Thickness(0, 1, 0, 3);
        capture.Children.Add(protocol);
        Put(body, capture, 1);
        var center = PageRows(Auto, Auto, Star, Auto, Auto, Auto, Auto);
        center.Margin = new Thickness(0, 3, 0, compact ? 7 : 8);
        status = new TextBlock { Name = "StateHeadline", Text = backend.State, Style = (Style)FindResource("ConnectionStatusText"),
            Margin = compact ? new Thickness(0) : new Thickness(0,3,0,5) };
        status.FontSize = (compact ? 20 : 22) * homeTextScale;
        Put(center, HomeLine(status, compact ? 32 : 44), 0);
        connect = new Button { Name = "ConnectButton", Style = (Style)FindResource("PowerButton") };
        connect.Click += async (_, _) => { try { await ToggleConnection(); } catch (Exception error) { ShowError(error); } };
        // The graph and header own their rows. Only the space between them
        // can size the orb, even at 200% OS text scale.
        connect.Width = connect.Height = compact ? 146 : 172;
        connect.FontSize = 18 * homeTextScale;
        center.RowDefinitions[2].MinHeight = compact ? 101 : 105;
        Put(center, new Viewbox { Child = connect, Stretch = Stretch.Uniform, StretchDirection = StretchDirection.DownOnly,
            MaxHeight = compact ? 152 : 184, Margin = compact ? new Thickness(0,2,0,3) : new Thickness(0,4,0,5) }, 2);
        detail = Text(backend.Caption, 12 * homeTextScale, "Secondary");
        detail.Name = "CauseText";
        detail.TextAlignment = TextAlignment.Center;
        detail.Margin = new Thickness(0,0,0,2);
        Put(center, HomeLine(detail, compact ? 22 : 29), 1);
        exit = Text("Exit IP: —", 13, "Safe");
        exit.Name = "ExitCaption";
        exit.Margin = new Thickness(0);
        exit.TextAlignment = TextAlignment.Center;
        Put(center, HomeLine(exit), 3);
        captureDetail = Text("", 11, "Secondary");
        captureDetail.Name = "CaptureCaption";
        captureDetail.Margin = new Thickness(0,1,0,1);
        captureDetail.TextAlignment = TextAlignment.Center;
        Put(center, HomeLine(captureDetail), 4);
        releaseProtection=AsyncAction("Disconnect",ReleaseProtection);
        releaseProtection.Name="ReleaseProtection";
        releaseProtection.ToolTip="Disconnect and remove the retained network protection.";
        releaseProtection.Visibility=Visibility.Collapsed;
        releaseProtection.HorizontalAlignment=HorizontalAlignment.Center;
        retryNow=AsyncAction("Retry now",()=>TrayAction("retry-now"));
        retryNow.Name="RetryNow"; retryNow.Visibility=Visibility.Collapsed;
        diagnose=AsyncAction("Diagnose",ConfirmDiagnosis);
        diagnose.Name="DiagnoseAction"; diagnose.Visibility=Visibility.Collapsed;
        diagnose.HorizontalAlignment=HorizontalAlignment.Center;
        signIn=Action("Sign in to Wi-Fi",()=>System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo("ms-settings:network-wifi") { UseShellExecute=true }));
        signIn.Name="PortalAction"; signIn.Visibility=Visibility.Collapsed;
        if(compact)
            foreach(var button in new[]{signIn,diagnose,releaseProtection,retryNow})
            {
                button.Padding=new Thickness(12,2,12,2);
                button.FontSize=12;
                button.Margin=new Thickness(2,0,2,0);
                button.MinHeight=28;
            }
        var checks=new StackPanel { Orientation=Orientation.Horizontal, HorizontalAlignment=HorizontalAlignment.Center };
        checks.Children.Add(releaseProtection);
        checks.Children.Add(retryNow);
        checks.Children.Add(signIn);
        checks.Children.Add(diagnose);
        Put(center,new Viewbox { Stretch=Stretch.Uniform, StretchDirection=StretchDirection.DownOnly, Child=checks },6);
        draftNotice = Text("", 11 * homeTextScale, "Caution"); if (compact) draftNotice.Margin = new Thickness(0);
        draftNotice.Name="DirtyBanner";
        draftNotice.TextAlignment = TextAlignment.Center; Put(center, HomeLine(draftNotice, compact ? 19 : 29), 5); Put(body, center, 2);
        var traffic = (FrameworkElement)TrafficPanel(compact); traffic.Name = "TrafficCard"; Put(body, traffic, 3);
        return body;
    }
    private async Task SelectProtocol(string selected)
    {
        if (selected == settings.Protocol || PrimaryConnectionAction() is ConnectionAction.Cancel or ConnectionAction.Stopping || quitInProgress) return;
        var profile = settings.Profiles.FirstOrDefault(item => item.Id == settings.SelectedId);
        if (selected == "REALITY" ? profile?.Xray == null : profile?.Hysteria == null) return;
        bool reconnect = backend.Running;
        if (reconnect && MessageBox.Show(this, "Reconnect using " + selected + "?", "Switch protocol", MessageBoxButton.OKCancel, MessageBoxImage.Question) != MessageBoxResult.OK) return;
        settings.Protocol = selected;
        settings.ChainReality = false;
        Changed();
        Navigate("Home");
        if (reconnect) await ConnectSelected();
    }
    private UIElement SettingsPage()
    {
        var body = PageRows(Auto, Star, Auto); Put(body, Text("CONNECTION & ROUTING", 10, "Secondary"), 0);
        var rows = Stack(); rows.Children.Add(SettingsRow("VPN configure", settings.Protocol + " · protocol & connection options", "VpnConfig"));
        var appTunnel = SettingsRow("App Tunnel", settings.CaptureMode == "Proxy" ? "Unavailable in Proxy · requires TUN mode" : "Executable exceptions · App rules win", "AppTunnel");
        appTunnel.Name = "AppTunnelSettings"; appTunnel.IsEnabled = settings.CaptureMode == "TUN" && CaptureCapabilities.TunAvailable; rows.Children.Add(appTunnel);
        rows.Children.Add(SettingsRow("Site Tunnel", "Domain / IP exceptions · " + ModeName(settings.Sites!.Mode), "SiteTunnel"));
        rows.Children.Add(SettingsRow("Routing presets", "LAN, mesh and DNS protection", "Presets"));
        rows.Children.Add(SettingsRow("Inspector", "Health checks and connection events", "Diagnostics"));
        rows.Children.Add(Action(settings.LightTheme ? "Switch to dark theme" : "Switch to light theme", () =>
        {
            settings.LightTheme = !settings.LightTheme;
            ApplyPalette();
            if (!previewOnly) Store.Save(settings);
            Navigate("Settings");
        }));
        Put(body, WidgetScroll(rows), 1);
        var footer = Text("Peregrine 1.0", 11, "Secondary");
        footer.TextAlignment = TextAlignment.Center;
        Put(body, footer, 2);
        return body;
    }
    private void RoutingPresets()
    {
        var items=Stack();
        void Option(string label,string hint,bool value,Action<bool> save,bool enabled=true)
        {
            var button=Action((value?"On   ":"Off   ")+label,()=>{
                save(!value); Changed(); CloseSheet(); RoutingPresets();
            });
            button.IsEnabled=enabled;
            var group=Stack();
            button.Background=Color(value?"Selected":"Canvas");
            button.Foreground=Color(value?"Link":"Body");
            group.Children.Add(button);
            group.Children.Add(Text(hint,12,"Secondary"));
            items.Children.Add(Card(group));
        }
        bool tun=settings.CaptureMode=="TUN";
        Option("LAN Direct","Allow verified on-link private subnets in TUN.",settings.LanDirect,x=>settings.LanDirect=x,tun);
        Option("ZeroTier / Tailscale","Use existing mesh routes and available MagicDNS. Routes owned by other apps are unchanged.",settings.MeshDirect,x=>settings.MeshDirect=x,tun);
        Option("DNS Shield","Refuse DoubleClick, Google Syndication, Analytics and App Measurement on captured DNS. This disables route exclusions and local DNS.",settings.DnsShield,x=>settings.DnsShield=x,tun);
        var game=Action("Game Direct · choose app",()=>{
            var choose=new Microsoft.Win32.OpenFileDialog { Filter="Application (*.exe)|*.exe", CheckFileExists=true };
            if(choose.ShowDialog(this)!=true) return;
            if(settings.Apps.Mode is "Disabled" or "Block" ||
                settings.Apps.Entries.Any(e=>AppFamilyMatcher.Paths.Equals(e.Value,choose.FileName) ||
                    (e.IncludeFamily && choose.FileName.StartsWith(System.IO.Path.GetDirectoryName(e.Value)+"\\",StringComparison.OrdinalIgnoreCase))))
                throw new InvalidOperationException("Enable App Tunnel and review existing rules before using Game Direct.");
            var next=settings.Snapshot();
            next.Apps.Entries.Add(new TunnelException { Kind="App", Value=choose.FileName, Action="Bypass" });
            next.Validate(); settings=next; Changed(); CloseSheet(); Navigate("AppTunnel");
        });
        game.IsEnabled=tun; items.Children.Add(game);
        items.Children.Add(Text("Bypass uses policy_direct. Existing app rules and stronger restrictions take precedence. Reconnect to apply changes.",12,"Secondary"));
        ShowSheet("Routing presets",items);
    }

    private Button SettingsRow(string title, string description, string target)
    {
        var grid = new Grid(); grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(42) }); grid.ColumnDefinitions.Add(new ColumnDefinition()); grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(16) });
        var labels = Stack(); labels.Children.Add(Text(title, 15)); labels.Children.Add(Text(description, 11, "Secondary")); Grid.SetColumn(labels,1); grid.Children.Add(labels);
        UIElement icon;
        if (target == "AppTunnel")
        {
            var boxes = new GeometryGroup();
            foreach (double x in new[] { 1d,12 }) foreach (double y in new[] { 1d,12 }) boxes.Children.Add(new RectangleGeometry(new Rect(x,y,7,7),1,1));
            boxes.Freeze(); icon = new System.Windows.Shapes.Path { Data=boxes,Stroke=Color("Link"),StrokeThickness=1.4,Width=21,Height=21,Stretch=Stretch.Uniform,VerticalAlignment=VerticalAlignment.Center,HorizontalAlignment=HorizontalAlignment.Left };
        }
        else icon = new TextBlock { Text = target switch { "SiteTunnel" => "\uE774", "Diagnostics" => "\uE9D9", "Presets" => "\uE8F1", _ => "\uE713" }, FontFamily = new FontFamily("Segoe MDL2 Assets"), FontSize=21, Foreground=Color("Link"), VerticalAlignment=VerticalAlignment.Center };
        grid.Children.Add(icon);
        var arrow = Text("›", 23, "Link"); arrow.VerticalAlignment = VerticalAlignment.Center; Grid.SetColumn(arrow, 2); grid.Children.Add(arrow);
        if (target == "Diagnostics")
        {
            inspectorBadge = Text("●", 12, "Caution");
            inspectorBadge.Name = "InspectorIssue";
            inspectorBadge.HorizontalAlignment = HorizontalAlignment.Right;
            inspectorBadge.VerticalAlignment = VerticalAlignment.Center;
            inspectorBadge.Visibility = Visibility.Collapsed;
            Grid.SetColumn(inspectorBadge, 1);
            grid.Children.Add(inspectorBadge);
            labels.Margin = new Thickness(0,0,20,0);
        }
        var button = Action("", () => { if (target == "Presets") RoutingPresets(); else Navigate(target); });
        button.Content = grid; button.HorizontalContentAlignment = HorizontalAlignment.Stretch; button.Padding = new Thickness(14, 11, 14, 11); button.Margin = new Thickness(0, 4, 0, 6); return button;
    }
    private async Task ApplyPolicy()
    {
        settings.Validate(); Changed(); if (backend.Running) await ConnectSelected(); Navigate("Home");
    }
    private static void ValidateHost(string value)
    {
        if (!IPAddress.TryParse(value, out _)) Policy.Validate(new CategoryRule { Entries = new() { value } }, true);
    }
    private UIElement ProtocolPage()
    {
        var body = PageRows(Auto, Star, Auto);
        Put(body, Text(settings.Protocol + " settings", 15), 0);
        var profile = settings.Profiles.FirstOrDefault(x => x.Id == settings.SelectedId); bool reality = settings.Protocol == "REALITY";
        if (profile == null || (reality ? profile.Xray == null : profile.Hysteria == null))
        {
            Put(body, Text("Import a profile that includes this protocol.", 13, "Secondary"), 1); Put(body, Action("Server profiles", () => Navigate("Profiles")), 2); return body;
        }
        var config = JsonNode.Parse(reality ? profile.Xray! : profile.Hysteria!)!;
        var remote = reality ? config["outbounds"]![0]!["settings"]!["vnext"]![0] : null;
        var uri = reality ? null : new Uri("tcp://" + config["server"]!.GetValue<string>());
        var form = Stack(); form.Children.Add(Text(profile.Name, 13, "Link"));
        form.Children.Add(Text("Server IP", 12)); var address = new TextBox { Text = reality ? remote!["address"]!.GetValue<string>() : uri!.Host.Trim('[', ']'), MaxLength = 253 }; form.Children.Add(address);
        form.Children.Add(Text("Server port", 12)); var port = new TextBox { Text = reality ? remote!["port"]!.ToString() : uri!.Port.ToString(), MaxLength = 5 }; form.Children.Add(port);
        form.Children.Add(Text("TLS server name (SNI)", 12)); var sni = new TextBox { Text = reality ? (string?)config["outbounds"]![0]!["streamSettings"]!["realitySettings"]!["serverName"] ?? "" : (string?)config["tls"]?["sni"] ?? "", MaxLength = 253 }; form.Children.Add(sni);
        ComboBox? fingerprint = null; CheckBox? chain = null;
        if (reality)
        {
            form.Children.Add(Text("TLS fingerprint", 12)); fingerprint = Combo(new[] { "chrome", "firefox", "edge", "safari" }, (string?)config["outbounds"]![0]!["streamSettings"]!["realitySettings"]!["fingerprint"] ?? "chrome", _ => { }); form.Children.Add(fingerprint);
            chain = new CheckBox { Content = "Use existing local HTTP proxy (advanced)", IsChecked = settings.ChainReality }; form.Children.Add(chain);
            form.Children.Add(Text("VLESS + REALITY + Vision · TCP\nDevice credentials remain in the imported profile.", 11, "Secondary"));
        }
        else form.Children.Add(Text("Hysteria 2 · QUIC / UDP\nFull-certificate pin enforced · BBR congestion control. Credentials and pin remain in the imported profile.", 11, "Secondary"));
        var ipv6 = new CheckBox { Content = "IPv6 DNS in TUN (requires VPS IPv6)", IsChecked = settings.AllowIpv6Dns }; form.Children.Add(ipv6);
        form.Children.Add(Text("IPv4 DNS is the default for VPS compatibility. Enable IPv6 only after its Internet path is working.", 11, "Secondary"));
        form.Children.Add(Text("Capture: " + settings.CaptureMode, 11, "Secondary"));
        Put(body, Card(WidgetScroll(form)), 1);
        Put(body, AsyncAction("Save & apply", async () =>
        {
            string host = address.Text.Trim(), name = sni.Text.Trim(); ProfileReader.Literal(host); ValidateHost(name);
            if (!int.TryParse(port.Text, out int number) || number is < 1 or > 65535) throw new InvalidOperationException("Port must be between 1 and 65535.");
            if (reality)
            {
                if (name.Length == 0) throw new InvalidOperationException("REALITY needs the SNI accepted by this server.");
                remote!["address"] = host; remote["port"] = number; var tls = config["outbounds"]![0]!["streamSettings"]!["realitySettings"]!;
                tls["serverName"] = name; tls["fingerprint"] = (string)fingerprint!.SelectedItem; profile.Xray = config.ToJsonString(); settings.ChainReality = chain!.IsChecked == true;
            }
            else { config["server"] = (host.Contains(':') ? "[" + host + "]" : host) + ":" + number; config["tls"]!["sni"] = name; profile.Hysteria = config.ToJsonString(); }
            settings.AllowIpv6Dns = ipv6.IsChecked == true;
            await ApplyPolicy();
        }), 2); return body;
    }
    private string appFilter="All", siteFilter="All";
    private AppRuleFailure? pendingRuleFailure;
    private Dictionary<TunnelException,AppRuleReview> appReview=new();
    private async Task ReviewApps(TunnelException[] rules,ListBox? list,TextBlock hint,Button review,
        AppRuleFailure? failure,CancellationToken token)
    {
        Dictionary<TunnelException,AppRuleReview> result;
        try
        {
            result=previewOnly ? AppRuleReview.Inspect(rules,failure,token) :
                await Task.Run(()=>AppRuleReview.Inspect(rules,failure,token),token);
        }
        catch(OperationCanceledException) when(token.IsCancellationRequested) { return; }
        if (token.IsCancellationRequested || page!="AppTunnel" || !settings.Apps.Entries.SequenceEqual(rules)) return;
        appReview=result;
        var issues=rules.Where(r=>result[r].Issue!=null).ToArray();
        list?.Items.Refresh();
        if(issues.Length==0) return;
        var first=issues.FirstOrDefault(r=>failure!=null && result[r].Issue==failure.Message) ?? issues[0];
        hint.Visibility=Visibility.Collapsed;
        review.Content=(issues.Length==1 ? "1 rule needs attention" : $"{issues.Length} rules need attention")+" · Review";
        review.ToolTip=result[first].Issue;
        review.Tag=first;
        review.Visibility=Visibility.Visible;
        if(failure!=null) list?.ScrollIntoView(first);
    }
    private UIElement TunnelEditor(bool apps)
    {
        var policy = apps ? settings.Apps : settings.Sites!; string target = apps ? "AppTunnel" : "SiteTunnel";
        var body = PageRows(Auto, Star, Auto); var header = Stack();
        if (apps && (settings.CaptureMode != "TUN" || !CaptureCapabilities.TunAvailable)) body.IsEnabled = false;
        header.Children.Add(Combo(ModeLabels, ModeName(policy.Mode), label => { policy.Mode = ModeValues[Array.IndexOf(ModeLabels, label)]; Changed(!apps || settings.CaptureMode == "TUN"); Navigate(target); }));
        var hint=Text(apps ? "App exceptions take priority over site rules." : "Exceptions override the default. Rules off tunnels all traffic.", 12, "Secondary");
        header.Children.Add(hint);
        if (apps)
        {
            var pickers = new System.Windows.Controls.Primitives.UniformGrid { Rows = 1, Columns = 2, Name = "AppPickers" };
            pickers.Children.Add(Action("Open apps", () => OpenApps(policy)));
            pickers.Children.Add(Action("+ Choose app.exe", () => EditException(policy, true, null)));
            header.Children.Add(pickers);
        }
        else header.Children.Add(Action("Add site group", () => EditException(policy, false, null)));
        if (!apps)
        {
            var transfer = new Grid();
            transfer.ColumnDefinitions.Add(new ColumnDefinition());
            transfer.ColumnDefinitions.Add(new ColumnDefinition());
            var import = AsyncAction("Import", ImportSiteTunnel); import.Name = "ImportSiteTunnel"; transfer.Children.Add(import);
            var export = AsyncAction("Export", ExportSiteTunnel); export.Name = "ExportSiteTunnel"; Grid.SetColumn(export, 1); transfer.Children.Add(export);
            header.Children.Add(transfer);
        }
        Put(body, header, 0);
        if (policy.Entries.Count == 0)
        {
            if (apps) appFilter = "All"; else siteFilter = "All";
        }
        var filter=apps?appFilter:siteFilter;
        var pills=new System.Windows.Controls.Primitives.UniformGrid { Name="ActionFilters", Rows=1,Margin=new Thickness(0,4,0,6) };
        foreach(var choice in new[]{"All","TunnelOnly","Tunnel","Bypass","Block"})
        {
            var chip=Action(choice=="TunnelOnly"?"Tunnel Only":choice,()=>{
                if(apps) appFilter=choice; else siteFilter=choice;
                Navigate(target);
            });
            chip.FontSize=11;
            chip.Padding=new Thickness(0);
            chip.Margin=new Thickness(1);
            chip.Height=32;
            chip.Background=Color(filter==choice?"Selected":"Card");
            chip.Foreground=Color(filter==choice?"Body":"Secondary");
            pills.Children.Add(chip);
        }
        if (policy.Entries.Count > 0) header.Children.Add(pills);
        bool none=!policy.Entries.Any(e=>filter=="All" || filter==e.Action);
        FrameworkElement list = none ? Text(filter=="All" ? (apps ? "No app exceptions yet." : "No site groups yet.") : "No matching rules", 13, "Secondary") : ExceptionList(policy, apps,filter);
        if(apps)
        {
            var failure=pendingRuleFailure;
            pendingRuleFailure=null;
            appReview=new();
            var review=new Button { Name="ReviewRules",Visibility=Visibility.Collapsed,Foreground=Color("Bad"),
                FontSize=12,Padding=new Thickness(4,1,4,1),MinHeight=26,Margin=new Thickness(0,2,0,2) };
            review.Click+=(_,_)=>EditException(policy,true,(TunnelException)review.Tag);
            header.Children.Insert(2,review);
            var rules=policy.Entries.ToArray();
            if(rules.Length!=0)
            {
                var stop=new CancellationTokenSource();
                body.Unloaded+=(_,_)=>stop.Cancel();
                body.Loaded+=async (_,_)=>{
                    try { await ReviewApps(rules,list as ListBox,hint,review,failure,stop.Token); }
                    catch(Exception) { hint.Text="Could not check app rules. Reopen App Tunnel to retry."; }
                };
            }
        }
        if (policy.Mode == "Disabled") { list.ToolTip = "Saved exceptions are ignored while rules are off."; }
        Put(body, Card(list), 1); var footer = Stack(); footer.Children.Add(Text(policy.Mode == "Disabled" ? "Rules off · saved exceptions are ignored" : policy.Entries.Count + (apps ? " app exceptions · not applied to Proxy" : " site groups · explicit Block exceptions first"), 10, "Secondary"));
        footer.Children.Add(apps && settings.CaptureMode != "TUN" ? Action("Save draft", () => { Policy.ValidateTunnel(policy, true); Changed(false); Navigate("Settings"); }) : AsyncAction("Save & apply", ApplyPolicy)); Put(body, footer, 2); return body;
    }
    private async void OpenApps(TunnelPolicy policy)
    {
        var rows=Stack();
        var loading=Text("Finding open apps…",12);
        rows.Children.Add(loading);
        ShowSheet("Open apps",rows);
        var opened=sheet;
        try
        {
            var open=await Task.Run(LiveProcessDiscovery.Snapshot);
            if (sheet!=opened) return;
            using var own=System.Diagnostics.Process.GetCurrentProcess();
            FillOpenApps(policy,rows,open.Where(p=>p.Session==own.SessionId));
        }
        catch(Exception)
        {
            rows.Children.Clear();
            rows.Children.Add(Text("App discovery is unavailable. Choose a local .exe file instead.",12,"Bad"));
        }
    }

    private void FillOpenApps(TunnelPolicy policy,StackPanel rows,System.Collections.Generic.IEnumerable<OpenImage> open)
    {
        rows.Children.Clear();
        var installed=policy.Entries.ToLookup(e=>PackagedImage.Resolve(e.Value),AppFamilyMatcher.Paths);
        foreach(var item in open.DistinctBy(p=>p.Path,AppFamilyMatcher.Paths)
            .OrderBy(p=>p.DisplayName,StringComparer.CurrentCultureIgnoreCase))
        {
            var prior=installed[item.Path].FirstOrDefault();
            var row=new DockPanel{LastChildFill=true,Background=Brushes.Transparent,Margin=new Thickness(0,3,0,3)};
            row.Children.Add(ExecutableIcon(item.Path));
            var pill=Action(prior?.Action??"Default",()=>EditException(policy,true,prior,item.Path));
            DockPanel.SetDock(pill,Dock.Right);row.Children.Add(pill);
            var title=Text(item.DisplayName,13);
            title.TextWrapping=TextWrapping.NoWrap;
            title.TextTrimming=TextTrimming.CharacterEllipsis;
            title.ToolTip=item.Path+"\nInstall root · "+item.Directory;
            title.VerticalAlignment=VerticalAlignment.Center;
            row.Children.Add(title);
            rows.Children.Add(row);
        }
        rows.Children.Add(Text("Only apps with a readable executable path are shown.",11,"Secondary"));
    }
    private void EditException(TunnelPolicy policy, bool apps, TunnelException? previous,string? fromOpen=null)
    {
        string? selected = fromOpen;
        if (apps && previous == null && selected==null) { var file = new OpenFileDialog { Filter = "Windows app (*.exe)|*.exe", CheckFileExists = true }; if (file.ShowDialog(this) != true) return; selected = file.FileName; }
        var panel = Stack();
        if(apps && previous!=null && appReview.TryGetValue(previous,out var check) && check.Issue!=null)
        {
            var warning=Text(check.Issue,12,"Bad");
            warning.Name="RuleIssueDetail";
            panel.Children.Add(warning);
        }
        panel.Children.Add(Text(apps ? "App executable" : "Target type", 13));
        var kind = Combo(apps ? new[] { "App" } : new[] { "Domain", "IP" }, previous?.Kind ?? (apps ? "App" : "Domain"), _ => { }); if (!apps) panel.Children.Add(kind);
        var name = new TextBox { Name="SiteGroupName", Text = previous?.Name ?? "", MaxLength = 80 };
        if (!apps) { panel.Children.Add(Text("Group name (optional)", 13)); panel.Children.Add(name); panel.Children.Add(Text("Targets", 13)); }
        var value = new TextBox { Name="ExceptionTargets", Text = previous?.Value ?? selected ?? "", MaxLength = apps ? 1024 : SiteTargets.InputLimit, AcceptsReturn = !apps, MinHeight = apps ? 0 : 100, MaxHeight = 180, TextWrapping = TextWrapping.Wrap, VerticalScrollBarVisibility = ScrollBarVisibility.Auto }; panel.Children.Add(value);
        if(apps && previous!=null)
        {
            value.Text=PackagedImage.Resolve(value.Text);
            panel.Children.Add(Action("Choose another .exe",()=>{
                var picker=new OpenFileDialog { Filter="Windows app (*.exe)|*.exe", CheckFileExists=true };
                if(picker.ShowDialog(this)==true) value.Text=picker.FileName;
            }));
        }
        panel.Children.Add(Text(apps ? "Use a dedicated app folder. Helpers outside this folder or installed later may start unprotected." : "Separate targets with commas or new lines. Domain includes subdomains. IP supports IPv4, IPv6, CIDR and trailing wildcards such as 2.2.2.*.", 11, "Secondary")); panel.Children.Add(Text("Action", 13));
        var family=new CheckBox{Content="Include installed helpers in this folder and subfolders",Foreground=Color("Body"),IsChecked=previous?.IncludeFamily==true};
        if(apps) panel.Children.Add(family);
        static string DisplayAction(string value) => value == "TunnelOnly" ? "Tunnel Only" : value;
        var action = Combo(Policy.Actions(settings.CaptureMode).Select(DisplayAction), DisplayAction(previous?.Action ?? "Tunnel"), _ => { });
        panel.Children.Add(action);
        if (settings.CaptureMode == "Proxy") panel.Children.Add(Text(Policy.TunnelRequired, 11, "Secondary"));
        var error = Text("", 12, "Bad"); panel.Children.Add(error);
        panel.Children.Add(Action("Save exception", () =>
        {
            try
            {
                var next = new TunnelException { IncludeFamily=apps && family.IsChecked==true, Kind = (string)kind.SelectedItem, Name = apps ? "" : name.Text.Trim(), Value = apps ? value.Text.Trim() : SiteTargets.Clean((string)kind.SelectedItem, value.Text), Action = (string)action.SelectedItem == "Tunnel Only" ? "TunnelOnly" : (string)action.SelectedItem };
                if (apps && (next.IncludeFamily || next.Action=="TunnelOnly") && !File.Exists(next.Value))
                    throw new InvalidOperationException("Choose an installed .exe before including helpers or locking the app.");
                var entries = policy.Entries.ToList(); if (previous == null) entries.Add(next); else entries[entries.IndexOf(previous)] = next;
                if (next.Action == "TunnelOnly" && settings.CaptureMode != "TUN") throw new InvalidOperationException(Policy.TunnelRequired);
                Policy.ValidateTunnel(new TunnelPolicy { Mode = policy.Mode, Entries = entries }, apps);
                policy.Entries = entries;
                Changed(!apps || settings.CaptureMode == "TUN"); CloseSheet(); Navigate(apps ? "AppTunnel" : "SiteTunnel");
            }
            catch (InvalidOperationException e) { error.Text = e.Message; }
        })); ShowSheet(previous == null ? "Add exception" : "Edit exception", panel);
    }
#if PEREGRINE_LAB
    internal FrameworkElement OpenAppsForTest()
    {
        if(!previewOnly) throw new InvalidOperationException("Preview only");
        var rows=Stack();
        ShowSheet("Open apps",rows);
        FillOpenApps(settings.Apps,rows,Enumerable.Range(1,48).Select(i=>
            new OpenImage(new ProcessBirth(i,i),0, $@"C:\Preview\App{i:00}.exe",$"App {i:00}",0)));
        layoutRoot.UpdateLayout();
        return sheet!;
    }
#endif
    internal FrameworkElement LayoutForTest(string target, Size size)
    {
        if (IsVisible) { Width = size.Width; Height = size.Height; }
        Navigate(target); layoutRoot.InvalidateMeasure(); layoutRoot.Measure(size); layoutRoot.Arrange(new Rect(size)); layoutRoot.UpdateLayout();
        Dispatcher.Invoke(() => { }, System.Windows.Threading.DispatcherPriority.ApplicationIdle); return layoutRoot;
    }
    internal FrameworkElement HomeForTest(Size size, double textScale, ConnectionAction action, string status)
    {
        if (!previewOnly) throw new InvalidOperationException("Synthetic states require a preview window.");
        homeTextScale = textScale;
        previewConnection = (action, status);
        return LayoutForTest("Home", size);
    }
    internal FrameworkElement RuleEditorForTest(Size size) { LayoutForTest("SiteTunnel",size);EditException(settings.Sites!,false,settings.Sites!.Entries[0]);layoutRoot.UpdateLayout();return layoutRoot; }
    internal void FillPreviewLogs() { for (int i = 0; i < 200; i++) backend.Log.Add("INFO", "backend.retry", "Synthetic layout preview · retry result " + i); }
    internal void UpdatePreviewLogs()
    {
        FillPreviewLogs();
        Refresh();
        Dispatcher.Invoke(() => { }, System.Windows.Threading.DispatcherPriority.ApplicationIdle);
    }
    internal void StopPreview() { exiting = true; timer.Stop(); backend.DisposeAsync().AsTask().GetAwaiter().GetResult(); Close(); }
}
