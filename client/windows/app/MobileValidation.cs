using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Input;
using System.Windows.Media.Imaging;

namespace PersonalVpn;

public static class MobileValidation
{
    private static void Assert(bool value, string reason) { if (!value) throw new InvalidOperationException(reason); }
    private static IEnumerable<FrameworkElement> Elements(DependencyObject parent)
    {
        for (int i = 0; i < VisualTreeHelper.GetChildrenCount(parent); i++)
        {
            var child = VisualTreeHelper.GetChild(parent, i); if (child is FrameworkElement element) yield return element;
            foreach (var nested in Elements(child)) yield return nested;
        }
    }
    private static void SavePreview(Visual root, Size size, string path)
    {
        var bitmap = new RenderTargetBitmap((int)size.Width, (int)size.Height, 96, 96, PixelFormats.Pbgra32);
        bitmap.Render(root);
        var encoder = new PngBitmapEncoder();
        encoder.Frames.Add(BitmapFrame.Create(bitmap));
        using var file = File.Create(path);
        encoder.Save(file);
    }

#if PEREGRINE_LAB
    private static void CheckAppSheet(MainWindow window,FrameworkElement view,string output)
    {
        var backdrop=Elements(view).Single(x=>x.Name=="PeregrineBackground");
        Assert(!backdrop.IsHitTestVisible && backdrop.ActualWidth>0,"Watermark must be passive");
        var mark=Elements(backdrop).OfType<System.Windows.Shapes.Path>().Single();
        Assert(mark.Opacity>0 && mark.Opacity<=.12 && mark.ActualWidth>0 &&
            mark.ActualWidth<=backdrop.ActualWidth*.26,"Watermark sizing drift");
        var bad=Elements(view).Single(x=>x.Name=="InvalidRule");
        var summary=Elements(bad).OfType<TextBlock>().Single(t=>t.Name=="RuleSummary");
        Assert(summary.Text.StartsWith("!") && summary.Foreground==window.FindResource("Bad") &&
            summary.ToolTip?.ToString()?.Contains("missing")==true,"Stale app is not identifiable");
        var review=Elements(view).OfType<Button>().Single(b=>b.Name=="ReviewRules");
        Assert(review.IsVisible,"Missing rule review shortcut");
        review.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
        window.UpdateLayout();
        Assert(Elements(view).Any(x=>x.Name=="RuleIssueDetail" && x.IsVisible) &&
            Elements(view).OfType<Button>().Any(x=>x.IsVisible && (x.Content as string)=="Choose another .exe"),
            "Missing rule must open its repair sheet");
        var sheet=window.OpenAppsForTest();
        var viewport=Elements(sheet).OfType<ScrollViewer>().Single();
        Assert(viewport.Name=="SheetViewport" && viewport.ScrollableHeight>0,"Expected one scrollable sheet");
        var heading=Elements(sheet).OfType<TextBlock>().Single(t=>t.Text=="Open apps");
        var origin=heading.TranslatePoint(new Point(),sheet);
        var row=Elements(viewport).OfType<DockPanel>().First(p=>p.Children.OfType<TextBlock>().Any(t=>t.Text=="App 02"));
        var title=row.Children.OfType<TextBlock>().Single();
        var pill=row.Children.OfType<Button>().Single();
        var wheelAt=new (UIElement Element,double X)[]{
            (title,6), (row,row.ActualWidth*.55), (pill,pill.ActualWidth*.5)
        };
        foreach(var (element,x) in wheelAt)
        {
            viewport.ScrollToTop(); window.UpdateLayout();
            var point=element.TranslatePoint(new Point(x,element.RenderSize.Height/2),sheet);
            Assert(sheet.InputHitTest(point) is UIElement,"Open app wheel target missing");
            var hit=(UIElement)sheet.InputHitTest(point);
            hit.RaiseEvent(new MouseWheelEventArgs(Mouse.PrimaryDevice,Environment.TickCount,-120)
                { RoutedEvent=Mouse.MouseWheelEvent });
            window.UpdateLayout();
            Assert(viewport.VerticalOffset>0 && heading.TranslatePoint(new Point(),sheet)==origin,
                "Wheel over row must scroll while keeping the sheet title visible");
            var up=(UIElement)sheet.InputHitTest(point);
            up.RaiseEvent(new MouseWheelEventArgs(Mouse.PrimaryDevice,Environment.TickCount,120)
                { RoutedEvent=Mouse.MouseWheelEvent });
            window.UpdateLayout();
            Assert(viewport.VerticalOffset==0,"Reverse wheel did not return to first app");
        }
        SavePreview(view,view.RenderSize,Path.Combine(output,"OpenApps.png"));
    }
#endif
    private static void CheckHomeLabels(MainWindow window, string output)
    {
        var size = new Size(380, 590);
        foreach (int scale in new[] { 100, 150, 200 })
        foreach (var (action, state) in new[]
        {
            (ConnectionAction.Connect, "Disconnected"), (ConnectionAction.Cancel, "Verifying"),
            (ConnectionAction.Disconnect, "Connected"), (ConnectionAction.Apply, "Connected"),
            (ConnectionAction.Stopping, "Disconnecting")
        })
        {
            var root = window.HomeForTest(size, scale / 100.0, action, state);
            var button = Elements(root).OfType<Button>().Single(x => x.Name == "ConnectButton");
            var label = Elements(button).OfType<TextBlock>().Single(x => x.Name == "PowerLabel");
            var bounds = button.TransformToAncestor(root).TransformBounds(new Rect(button.RenderSize));
            Assert(bounds.Width >= 96 && bounds.Height >= 96 && bounds.Bottom <= size.Height, $"Power target clipped at {scale}% ({action}).");
            Assert(label.Text == ConnectionActions.Label(action) && label.FontSize >= 18 * scale / 100.0, $"Power label or font lost at {scale}% ({action}).");
            var formatted = new FormattedText(label.Text, CultureInfo.CurrentUICulture, label.FlowDirection,
                new Typeface(label.FontFamily, label.FontStyle, label.FontWeight, label.FontStretch), label.FontSize,
                label.Foreground, VisualTreeHelper.GetDpi(label).PixelsPerDip);
            // The caption now has its own fit box. Measure the actual transformed
            // ink, including its scale, against the same circular boundary.
            var transform = label.TransformToAncestor(button);
            var ink = transform.TransformBounds(formatted.BuildGeometry(new Point()).Bounds);
            Assert(label.TextWrapping == TextWrapping.NoWrap && label.ActualWidth+1 >= formatted.Width &&
                label.ActualHeight <= formatted.Height+1, $"Power label split at {scale}% ({action}).");
            Assert(ink.Height >= 9 && ink.Width > 0, $"Unreadable power label at {scale}% ({action}).");
            var radius = button.ActualWidth / 2 - 10;
            foreach (var corner in new[] { ink.TopLeft, ink.TopRight, ink.BottomLeft, ink.BottomRight })
            {
                var distance = corner - new Point(button.ActualWidth / 2, button.ActualHeight / 2);
                Assert(distance.Length <= radius, $"Power label extends past the circle at {scale}% ({action}).");
            }
            Assert(formatted.Height <= label.ActualHeight + 1, $"Power label clipped at {scale}% ({action}).");
            Rect Slot(FrameworkElement control) => control.TransformToAncestor(root).TransformBounds(new Rect(control.RenderSize));
            var graph = Slot(Elements(root).Single(x => x.Name=="TrafficCard"));
            var tabs = Slot(Elements(root).Single(x => x.Name=="BottomTabs"));
            Assert(graph.Height >= 60 && bounds.Bottom <= graph.Top && graph.Bottom <= tabs.Top+1 &&
                tabs.Bottom <= size.Height+1 && !Elements(root).OfType<ScrollViewer>().Any(x => x.IsVisible),
                $"Text scale {scale}% displaced Home widgets ({action}) graph={graph} tabs={tabs}.");
            if (action == ConnectionAction.Apply)
            {
                var notice = Elements(root).OfType<TextBlock>().Single(x => x.Name=="DirtyBanner");
                Assert(notice.IsVisible && notice.TextWrapping==TextWrapping.NoWrap && notice.ActualHeight>0 &&
                    Slot(notice).Top>=bounds.Bottom && Slot(notice).Bottom<=graph.Top+1,
                    $"Pending change notice lost at {scale}%");
            }
            SavePreview(root, size, Path.Combine(output, $"Home-{action}-{scale}.png"));
        }
        window.HomeForTest(size, 1, ConnectionAction.Connect, "Disconnected");
    }
    private static void CheckTrafficWindow()
    {
        var chart = new TrafficChart();
        var replay = new Queue<TrafficSample>();
        var start = DateTime.UnixEpoch;
        for (int ms = 0; ms <= 90000; ms += 500)
        {
            var point = new TrafficSample(start.AddMilliseconds(ms), ms, ms, 500, 1000, true, 3);
            TrafficWindow.Append(replay, point);
            chart.Sample(point);
            if (ms == 30000) Assert(chart.VisibleSeconds == 30, "Graph fabricated pre-session history.");
        }
        Assert(chart.VisibleSeconds == 60 && chart.SampleCount == 121 && replay.Count == 121 &&
            replay.Peek().Time == start.AddSeconds(30), "500 ms polls truncated the 60-second traffic window.");
        var reopened = new TrafficChart();
        foreach (var point in replay) reopened.Sample(point);
        reopened.Sample(replay.Last());
        Assert(reopened.VisibleSeconds == 60 && reopened.SampleCount == 121, "Home replay lost history or duplicated the latest point.");
        reopened.Sample(replay.Last() with { Time = start.AddSeconds(151) });
        Assert(reopened.SampleCount == 1, "Stale graph points survived a long gap.");
    }

    public static List<string> PolicyChecks()
    {
        var checks = new List<string>();
        SiteGroupValidation.Run(); checks.Add("named multi-target sites, wildcard/CIDR normalization, legacy settings and all routing compiler members");
        var legacy = new Settings { Traffic = "Rules", Websites = new CategoryRule { Mode = "Tunnel", Entries = new() { "example.com" } } };
        Policy.Upgrade(legacy); Assert(legacy.Sites!.Mode == "Bypass" && legacy.Sites.Entries.Single().Action == "Tunnel", "Legacy migration changed defaults or exceptions.");
        foreach (string mode in new[] { "Tunnel", "Bypass", "Block", "Disabled" })
        {
            var settings = new Settings { Sites = new TunnelPolicy { Mode = mode, Entries = new() { new() { Kind = "Domain", Value = "example.com", Action = "Tunnel" } } } };
            var rules = Policy.Compile(settings); Assert((string?)rules.Last()?["outboundTag"] == Policy.Tag(mode == "Disabled" ? "Tunnel" : mode), "Site default action failed.");
            Assert(rules.Count == (mode == "Disabled" ? 2 : 3), "Rules-off must retain but ignore exceptions.");
            if (mode == "Block") Assert((string?)rules[1]?["outboundTag"] == "tunnel", "Tunnel exception must override a Block default.");
        }
        var scale = new ChartScale(); double spike = scale.Update(8000000);
        Assert(spike >= 8000000 && ChartScale.Nice(5001) == 5120, "Graph scale clips a spike or loses rounded ticks.");
        for (int i = 0; i < 14; i++) Assert(scale.Update(0) == spike,"Graph scale shrank before a quiet window.");
        Assert(scale.Update(0) == spike / 2,"Graph scale did not settle gradually.");
        Assert(LatencyTarget.From(new ServerProfile { Hysteria = "{\"server\":\"[2001:db8::1]:8443\"}" }) == new LatencyTarget("2001:db8::1",8443), "IPv6 latency endpoint parsing failed.");
        Assert(new LatencyResult(Checked: DateTime.UtcNow,Reason:"TCP unavailable").Label != "Offline", "TCP failure must not claim the UDP VPN is offline.");
        checks.Add("traffic shared scale covers spikes and settles slowly; latency parses IPv6 and distinguishes TCP from VPN health");
        checks.Add("site defaults, exception over Block default, rules-off, legacy migration");
        var policy = new Settings { Sites = new TunnelPolicy { Mode = "Block", Entries = new() { new() { Kind = "Domain", Value = "example.com", Action = "Block" } } }, Apps = new TunnelPolicy { Mode = "Tunnel", Entries = new() { new() { Kind = "App", Value = @"C:\Apps\browser.exe", Action = "Bypass" } } } };
        var plan = TunPlan.Compile(policy, new[] { "203.0.113.10", "2001:db8::10" }, new[] { @"C:\PersonalVPN\cores\xray.exe", @"C:\PersonalVPN\cores\hysteria.exe" });
        Assert((string?)plan["dns"]!["strategy"] == "ipv4_only", "Default TUN DNS must not advertise unusable IPv6 destinations.");
        var dual = policy.Snapshot(); dual.AllowIpv6Dns = true;
        Assert((string?)TunPlan.Compile(dual, new[] { "203.0.113.10" }, new[] { @"C:\PersonalVPN\cores\xray.exe" })["dns"]!["strategy"] == "prefer_ipv4", "Explicit IPv6 DNS option was ignored.");
        var tunRules = plan["route"]!["rules"]!.AsArray();
        Assert((string?)tunRules[3]?["outbound"] == "direct" && tunRules[3]?["process_path_regex"] != null && (string?)tunRules[4]?["action"] == "reject", "App exception must beat a conflicting site Block.");
        Assert(plan["inbounds"]![0]!["route_exclude_address"]!.AsArray().Count == 2, "Transport recursion exclusions lost.");
        var before = Policy.Compile(policy).ToJsonString(); policy.Apps.Entries[0].Action = "Block"; Assert(before == Policy.Compile(policy).ToJsonString(), "App draft must never affect Proxy routing.");
        bool rejected = false; try { Policy.ValidateTunnel(new TunnelPolicy { Entries = new() { new() { Kind = "App", Value = "browser.exe" } } }, true); } catch (InvalidOperationException) { rejected = true; }
        Assert(rejected, "An ambiguous executable name was accepted.");
        Assert(System.Text.RegularExpressions.Regex.IsMatch(@"c:\APPS\BROWSER.EXE", TunPlan.PathPattern(@"C:\Apps\browser.exe")), "Windows executable matching must ignore path casing.");
        checks.Add("Wintun plan app-before-site precedence, transport exclusions, Proxy ignores app drafts, full executable paths"); return checks;
    }
#if PEREGRINE_LAB
    private static double Luma(Brush brush)
    {
        var c = ((SolidColorBrush)brush).Color;
        double Component(double x) => x <= .04045 ? x / 12.92 : Math.Pow((x+.055)/1.055,2.4);
        return .2126*Component(c.R/255d)+.7152*Component(c.G/255d)+.0722*Component(c.B/255d);
    }
    private static double Contrast(Brush a, Brush b)
    {
        var x = Luma(a); var y = Luma(b);
        return (Math.Max(x,y)+.05)/(Math.Min(x,y)+.05);
    }
    public static int Peregrine(string[] args)
    {
        string output = Path.GetFullPath(Program.Option(args, "--output")!);
        Directory.CreateDirectory(output);
        string report = Path.Combine(output,"results.txt");
        void Log(string line) => File.AppendAllText(report, line + Environment.NewLine);
        try
        {
            _ = new Application { ShutdownMode = ShutdownMode.OnExplicitShutdown };
            CheckTrafficWindow();
            Log("60-second live and reopened traffic graph at 500 ms cadence, warmup and idle gap passed");
            var clean = InspectorExport.Redact(new(DateTime.Now,"INFO","backend.health.trace",
                "server=192.0.2.5 path=private.example secret=Data failed_stage=tls stages_ms={\"tls\":73} bypass_mode=policy_direct trigger=explicit_user"));
            Assert(clean.Message == "failed_stage=tls bypass_mode=policy_direct trigger=explicit_user tls_ms=73", "Unexpected export fields");
            var actual = new SessionLog();
            for(int i=0;i<1400;i++) actual.Add("INFO","backend.retry",new string('測',700));
            Assert(actual.Bytes <= 1048576 && actual.Snapshot().Length is >0 and <=1000, "Log limits exceeded");
            Log("P4-08/09 bounded log and allowlisted export passed");
            foreach(bool light in new[] {false,true})
            {
                var p = new ServerProfile { Name = "Fixture profile with a deliberately long name to test compact windows",
                    Hysteria = """{"server":"127.0.0.1:443","auth":"fixture","tls":{"sni":"fixture.test"}}""" };
                var settings = new Settings { LightTheme = light, Profiles = new() {p}, SelectedId = p.Id };
                var window = new MainWindow(settings, preview:true) { WindowStyle = WindowStyle.None,
                    WindowStartupLocation = WindowStartupLocation.Manual, Left = -30000, Top = -30000,
                    MinWidth=0, MinHeight=0, ShowInTaskbar=false, ShowActivated=false };
                window.Show();
                try
                {
                    Assert(window.HiddenCloseForTest(), "Taskbar or tray visibility lost");
                    // A hosted desktop can cap top-level HWNDs below 1180 px.
                    // Keep a 380 x 590 DIP host. Lay out a full pixel surface first,
                    // then fit that surface to the live window for presentation only.
                    var content = (FrameworkElement)window.Content;
                    window.Content = null;
                    window.UpdateLayout();
                    var surface = new Grid();
                    surface.Children.Add(content);
                    var host = new Viewbox { Stretch = Stretch.Uniform, Child = surface };
                    window.Content = host;
                    foreach(int pct in new[]{100,150,200})
                    {
                        double factor = pct/100d;
                        foreach(var state in Enum.GetNames<VpnState>())
                        {
                            var action = state switch {
                                "Connected"=>ConnectionAction.Disconnect,
                                "Disconnected" or "Error" or "ActionRequired"=>ConnectionAction.Connect,
                                "Paused"=>ConnectionAction.Retry,
                                "Disconnecting"=>ConnectionAction.Stopping,
                                _=>ConnectionAction.Cancel };
                            var size = new Size(380,590);
                            var root = window.HomeForTest(size,1,action,state);
                            surface.Width = size.Width * factor;
                            surface.Height = size.Height * factor;
                            root.LayoutTransform = new ScaleTransform(factor,factor);
                            window.UpdateLayout();
                            window.Dispatcher.Invoke(() => {}, System.Windows.Threading.DispatcherPriority.ApplicationIdle);
                            Assert(surface.RenderSize == new Size(size.Width*factor, size.Height*factor) &&
                                   Math.Abs(root.ActualHeight-size.Height)<1 && Math.Abs(root.ActualWidth-size.Width)<1,
                                   $"Invalid {pct}% viewport: {surface.RenderSize} root={root.RenderSize}");
                            var elements = Elements(root).ToArray();
                            var button = elements.OfType<Button>().Single(x=>x.Name=="ConnectButton");
                            var label = elements.OfType<TextBlock>().Single(x=>x.Name=="PowerLabel");
                            var cause = elements.OfType<TextBlock>().Single(x=>x.Name=="CauseText");
                            var tabs = elements.OfType<Grid>().Single(x => x.Name == "BottomTabs");
                            Assert(tabs.Children.OfType<Button>().Select(x => x.Content as string).SequenceEqual(new[] { "Home", "Settings" }),
                                "Expected two fully labelled Home / Settings tabs");
                            Assert(elements.OfType<TextBlock>().Single(x => x.Name == "PageTitle").Text == "Home", "Unexpected Home heading");
                            Assert(elements.OfType<ComboBox>().Single(x=>x.Name=="HomeProtocol").Items.Cast<string>().All(x=>x is "REALITY" or "Hysteria 2"),
                                "Capture mode must stay outside the protocol selector");
                            var headline = elements.OfType<TextBlock>().Single(x => x.Name=="StateHeadline");
                            Assert(headline.Text == (state == "Disconnecting" ? "Stopping…" : state), $"Unexpected headline {headline.Text} for {state}");
                            var caption = elements.OfType<TextBlock>().Single(x => x.Name=="CaptureCaption");
                            var exit = elements.OfType<TextBlock>().Single(x => x.Name=="ExitCaption");
                            Rect Bounds(FrameworkElement x) => x.TransformToAncestor(surface).TransformBounds(new Rect(x.RenderSize));
                            Assert(caption.Text == "Proxy" && Bounds(cause).Bottom<=Bounds(button).Top+1 &&
                                Bounds(exit).Bottom<=Bounds(caption).Top+1, "Home cause / capture hierarchy lost");
                            if (state is "Disconnected" or "Connected" or "Connecting" or "Verifying")
                                Assert(!elements.Any(x=>x.IsVisible && x.Name is "RetryNow" or "DiagnoseAction"),"Unwanted recovery action");
                            if (state is "CaptivePortal" or "WaitingForInternet")
                                Assert(elements.Any(x=>x.IsVisible && x.Name=="RetryNow"),"Missing post-login VPN check");
                            var serverCard=elements.OfType<Button>().Single(x=>x.Name=="ServerCard");
                            var endpoint=elements.OfType<TextBlock>().Single(x=>x.Name=="ProfileDetail");
                            var title = elements.OfType<TextBlock>().Single(x => x.Name=="ProfileName");
                            var latency = elements.OfType<TextBlock>().Single(x => x.Name=="ProfileLatency");
                            Assert(title.TextTrimming == TextTrimming.CharacterEllipsis && title.Text==p.Name &&
                                Bounds(title).Bottom <= Bounds(endpoint).Top + 1 &&
                                Math.Max(Bounds(title).Right, Bounds(endpoint).Right) <= Bounds(latency).Left + 1,
                                $"Profile labels overlap at {pct}% {state}");
                            foreach (var line in new[]{title,endpoint,latency,headline,cause,label,caption,exit})
                                Assert(line.TextWrapping==TextWrapping.NoWrap && !line.Text.Contains('\n') &&
                                    Bounds(line).Width > 0 && Bounds(line).Height > 0, $"Invalid single line {line.Name} {state} {pct}%");
                            var endpointRect=endpoint.TransformToAncestor(serverCard).TransformBounds(new Rect(endpoint.RenderSize));
                            Assert(endpointRect.Height>0 && endpointRect.Bottom<=serverCard.ActualHeight-serverCard.Padding.Bottom-serverCard.BorderThickness.Bottom+0.5 &&
                                   endpoint.ActualHeight+1>=endpoint.DesiredSize.Height-endpoint.Margin.Top-endpoint.Margin.Bottom,
                                   $"Profile endpoint cut short at {pct}% {endpointRect}");
                            var graph=elements.Single(x=>x.Name=="TrafficCard");
                            var top=graph.TransformToAncestor(window).TransformBounds(new Rect(graph.RenderSize)).Top;
                            var pixelTop=graph.TransformToAncestor(surface).TransformBounds(new Rect(graph.RenderSize)).Top;
                            var dependent=elements.Where(x=>x.IsVisible && x.Name is "ReleaseProtection" or "DiagnoseAction" or "PortalAction" or "ExitCaption" or "CaptureCaption" or "RetryNow" or "DirtyBanner");
                            foreach(var control in new FrameworkElement[]{button,label,cause,headline}.Concat(dependent))
                            {
                                var pixels = control.TransformToAncestor(surface).TransformBounds(new Rect(control.RenderSize));
                                Assert(pixels.Left>=-1 && pixels.Top>=-1 && pixels.Height>0 &&
                                    pixels.Bottom<=surface.Height+1 && pixels.Bottom<=pixelTop+1 && pixels.Right<=surface.Width+1,
                                    $"Pixel clipping {control.Name} {state} {pct}% {pixels} graphTop={pixelTop} surface={surface.RenderSize}");
                                var bounds = control.TransformToAncestor(window).TransformBounds(new Rect(control.RenderSize));
                                Assert(control.IsVisible && bounds.Left>=-1 && bounds.Top>=-1 && bounds.Height>0 &&
                                    bounds.Bottom<=window.ActualHeight+1 && bounds.Bottom<=top+1 && bounds.Right<=window.ActualWidth+1,
                                    $"Clipping {control.Name} {state} {pct}% {bounds} graphTop={top} window={window.RenderSize}");
                            }
                            Assert(button.TransformToAncestor(root).TransformBounds(new Rect(button.RenderSize)).Height>=96,"Compact power target is too small");
                            Assert(!string.IsNullOrWhiteSpace(cause.Text) && label.Text==ConnectionActions.Label(action), "Cause/action missing");
                            Assert(cause.ActualHeight+1>=cause.DesiredSize.Height-cause.Margin.Top-cause.Margin.Bottom, "Cause cut short");
                            var ratio = Math.Min(Contrast(button.Foreground,button.Background), Contrast(cause.Foreground,window.Background));
                            Assert(ratio >= 4.5,$"Insufficient contrast {ratio}");
                            Log($"P4-03 light={light} scale={pct} state={state} contrast={ratio:F3} cause={cause.Text}");
                            if(state is "Verifying" or "Reconnecting" or "Paused" or "Connected" or "Disconnected" or "Degraded" or "Error")
                                SavePreview(surface, surface.RenderSize,Path.Combine(output,$"{light}-{pct}-{state}.png"));
                            root.LayoutTransform=Transform.Identity;
                        }
                    }
                    surface.Children.Remove(content);
                    window.Content = content;
                    window.UpdateLayout();
                    var homeOutput = Path.Combine(output, light ? "day" : "night");
                    Directory.CreateDirectory(homeOutput);
                    CheckHomeLabels(window, homeOutput);
                    Log($"Home single-line Power and profile slots passed at 100/150/200% light={light}");
                    var mobile = new Size(438,750);
                    window.HomeForTest(mobile,1,ConnectionAction.Cancel,"Degraded");
                    var warning = window.LayoutForTest("Settings",mobile);
                    Assert(Elements(warning).Single(x=>x.Name=="InspectorIssue").IsVisible, "Inspector warning missing");
                    SavePreview(warning,mobile,Path.Combine(output,$"{light}-SettingsWarning.png"));
                    window.HomeForTest(mobile,1,ConnectionAction.Disconnect,"Connected");
                    Assert(!Elements(window.LayoutForTest("Settings",mobile)).Single(x=>x.Name=="InspectorIssue").IsVisible, "Stale warning after recovery");
                    window.FillPreviewLogs();
                    var inspector = window.LayoutForTest("Diagnostics",new Size(438,750));
                    var log = Elements(inspector).OfType<TextBox>().Single(t=>t.IsReadOnly && t.AcceptsReturn);
                    Assert(log.VerticalOffset>0 && log.VerticalOffset>=log.ExtentHeight-log.ViewportHeight-2,"Inspector did not start at latest");
                    log.ScrollToHome(); window.UpdateLayout();
                    window.UpdatePreviewLogs();
                    Assert(log.VerticalOffset<1,"Reading position moved after appending");
                    SavePreview(inspector,mobile,Path.Combine(output,$"{light}-Inspector.png"));
                    settings.CaptureMode="TUN";
                    foreach (string page in new[]{"Settings","Profiles","AppTunnel","SiteTunnel"})
                    {
                        var view=window.LayoutForTest(page,mobile);
                        SavePreview(view,mobile,Path.Combine(output,$"{light}-{page}.png"));
                        if(page is not ("AppTunnel" or "SiteTunnel")) continue;
                        Assert(!Elements(view).Any(x=>x.Name=="ActionFilters"), "Filters visible without rules");
                        var back=Elements(view).OfType<Button>().Single(x=>x.Name=="BackButton");
                        var icon=(FrameworkElement)back.Content;
                        var box=icon.TransformToAncestor(back).TransformBounds(new Rect(icon.RenderSize));
                        Assert(box.Left>=0 && box.Top>=0 && box.Right<=back.ActualWidth && box.Bottom<=back.ActualHeight && box.Height>0, "Back icon clipped");
                        if (page=="AppTunnel")
                        {
                            var pair=Elements(view).Single(x=>x.Name=="AppPickers");
                            var buttons=Elements(pair).OfType<Button>().ToArray();
                            Assert(buttons.Length==2 && Math.Abs(buttons[0].ActualWidth-buttons[1].ActualWidth)<=1 &&
                                buttons[0].TranslatePoint(new Point(),pair).Y==buttons[1].TranslatePoint(new Point(),pair).Y, "Pickers must split one row");
                            settings.Apps.Entries.Add(new TunnelException { Value=@"C:\Apps\Browser.exe", Kind="App", Action="TunnelOnly" });
                        }
                        else settings.Sites!.Entries.Add(new TunnelException { Value="example.com", Kind="Domain", Action="Block" });
                        view=window.LayoutForTest(page,mobile);
                        var filters=Elements(view).Single(x=>x.Name=="ActionFilters");
                        Assert(Elements(filters).OfType<Button>().Count()==5, "Missing action filters after adding a rule");
                        SavePreview(view,mobile,Path.Combine(output,$"{light}-{page}Rules.png"));
                        if(page=="AppTunnel")
                        {
                            CheckAppSheet(window,view,homeOutput);
                            Log($"App Tunnel missing-rule repair and wheel on label, gap and button passed light={light}");
                        }
                    }
                    foreach (string name in new[] { "Body","Secondary","Safe","Link","Bad","Caution" })
                        foreach(string surfaceName in new[] { "Canvas","Card","Selected" })
                            Assert(Contrast((Brush)window.FindResource(name),(Brush)window.FindResource(surfaceName))>=4.5, $"Low contrast {name}/{surfaceName}");
                }
                finally { window.StopPreview(); }
            }
            var tray = TrayValidation.Checks();
            foreach (string line in tray) Log(line);
            Assert(tray.Any(x=>x.StartsWith("native input: single-request")), "Native tray interaction missing");
            NativeTrayValidation.CheckExplorer();
            return 0;
        }
        catch(Exception ex) { Log(ex.ToString()); return 1; }
    }
#endif
    public static int Run(string[] args)
    {
        MainWindow? window = null; var checks = new List<string>();
        try
        {
            checks.AddRange(PolicyChecks()); _ = Application.Current ?? new Application { ShutdownMode = ShutdownMode.OnExplicitShutdown };
            var executableIcon=AppIcons.Load(Environment.ProcessPath!).GetAwaiter().GetResult();
            Assert(executableIcon!=null && executableIcon.IsFrozen && executableIcon.PixelWidth==32,"Local app resource icon was not extracted safely.");
            Assert(ReferenceEquals(executableIcon,AppIcons.Load(Environment.ProcessPath!).GetAwaiter().GetResult()),"App icon cache did not reuse the frozen bitmap.");
            checks.AddRange(TrayValidation.Checks());
            var chart = new TrafficChart(); var meter = new TrafficMeter(); meter.Reset(); meter.Update(100,200); chart.Sample(meter.Snapshot);
            meter.BeginCore(); meter.Update(10,20); chart.Sample(meter.Snapshot); Assert(chart.SampleCount == 2,"Core reconnect must retain current-session graph data.");
            meter.Reset(); chart.Sample(meter.Snapshot); Assert(chart.SampleCount == 0,"New connection retained an old graph.");
            checks.Add("traffic chart clears a new session and retains same-session core recovery");
            CheckTrafficWindow();
            checks.Add("60-second live and reopened traffic graph at 500 ms cadence, warmup and idle gap");
            string output = Path.GetFullPath(Program.Option(args, "--output") ?? throw new InvalidOperationException("Layout output folder required.")); Directory.CreateDirectory(output);
            var profile = new ServerProfile { Name = "Japan · preview", Country = "JP", Hysteria = """{"server":"203.0.113.10:443","auth":"synthetic-test-only","tls":{"sni":"test.example","insecure":true,"pinSHA256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}}""" };
            var settings = new Settings { Profiles = new() { profile }, SelectedId = profile.Id };
            Policy.Upgrade(settings);
            settings.Sites!.Entries.Add(new TunnelException { Kind="IP", Name="Private lab", Value="2.2.2.*,10.46.136.6,2.2.2.2", Action="Bypass" });
            settings.Sites.Entries.Add(new TunnelException { Kind="Domain", Value=string.Join(", ",Enumerable.Range(0,10).Select(i=>"a-very-long-domain"+i+".example")), Action="Tunnel" });
            settings.Sites.Entries.Add(new TunnelException { Kind="Domain", Name="Web services", Value="www.google.com,www.youtube.com", Action="Block" });
            for (int i = 0; i < 120; i++) settings.Sites!.Entries.Add(new TunnelException { Kind = "Domain", Value = "site" + i + ".example", Action = i % 2 == 0 ? "Tunnel" : "Block" });
            settings.Apps.Entries.Add(new TunnelException { Kind = "App", Value = Environment.ProcessPath!, Action = "Bypass" });
            settings.Apps.Entries.Add(new TunnelException { Kind = "App", Value = @"C:\Apps\missing-browser.exe", Action = "Block" });
            window = new MainWindow(settings, preview: true);
            window.FillPreviewLogs();
            // TextBox scroll metrics are published after a real presentation
            // source/layout pass. Keep this synthetic window offscreen/inactive.
            window.WindowStartupLocation = WindowStartupLocation.Manual; window.WindowStyle = WindowStyle.None;
            window.MinHeight = window.MinWidth = 0; window.Left = window.Top = -30000;
            window.ShowActivated = false; window.ShowInTaskbar = false; window.Show();
            Assert(window.HiddenCloseForTest(), "Closing must hide to tray without stopping backend or clearing logs.");
            checks.Add("X hides to tray; restoring shows the taskbar button; minimizing retains it; backend session logs survive");
            foreach (var size in new[] { new Size(380, 590), new Size(438, 750), new Size(768, 1024), new Size(1280, 760) })
            foreach (string page in new[] { "Home", "Settings", "AppTunnel", "SiteTunnel", "Diagnostics", "VpnConfig", "Profiles" })
            {
                var root = window.LayoutForTest(page, size); var elements = Elements(root).ToArray();
                if (page == "Home")
                {
                    Assert(!elements.OfType<ScrollViewer>().Any(x => x.IsVisible), "Home must not have an outer scrollbar.");
                    foreach (string name in new[] { "ServerCard", "CaptureSelector", "ConnectButton", "TrafficCard" })
                    {
                        var item = elements.Single(x => x.Name == name); var bounds = item.TransformToAncestor(root).TransformBounds(new Rect(item.RenderSize));
                        if (name == "ConnectButton") Assert(bounds.Height >= 96, "Connect button must remain readable at minimum height; actual=" + bounds.Height);
                        Assert(bounds.Top >= -.5 && bounds.Bottom <= size.Height + .5 && bounds.Left >= -.5 && bounds.Right <= size.Width + .5 && bounds.Height > 20, "Home widget clipped: " + name);
                    }
                    Assert(elements.OfType<ComboBox>().Single(x => x.Name == "HomeProtocol").SelectedItem as string == settings.Protocol, "Home protocol selector missing.");
                    Assert(elements.OfType<TrafficChart>().Single().ActualHeight >= 60, "Grid/scale labels lost their graph viewport.");
                    Assert(window.BusyCaptureForTest(), "Capture selector must be disabled and retain actual mode during connection operations.");
                    var server = elements.Single(x => x.Name == "ServerCard"); Assert(server.ActualWidth <= 460, "Maximized window lost the centered mobile column.");
                }
                if (page == "Settings") Assert(!elements.OfType<Button>().Single(x => x.Name == "AppTunnelSettings").IsEnabled, "App Tunnel must remain visible but disabled in Proxy.");
                if (page == "AppTunnel")
                {
                    Assert(elements.OfType<Image>().Any(x=>ReferenceEquals(x.Source,executableIcon)),"App Tunnel did not display the cached executable icon.");
                    Assert(!elements.OfType<Button>().Single(x => x.Content as string == "+ Choose app.exe").IsEnabled, "Disabled App Tunnel has an active app picker.");
                    Assert(!elements.OfType<Button>().Single(x => x.Content as string == "Save draft").IsEnabled, "Disabled App Tunnel has an active save action.");
                }
                if (page is "AppTunnel" or "SiteTunnel")
                {
                    var list=elements.OfType<ListBox>().Single();
                    Assert(VirtualizingStackPanel.GetIsVirtualizing(list) && elements.OfType<TextBlock>().Count(x=>x.Name=="RuleSummary")<=20,"Rule list lost viewport virtualization.");
                    Assert(!elements.OfType<TextBlock>().Any(x=>x.Text.Contains(" → ")),"Rule type/action second line remains.");
                    foreach(var label in elements.OfType<TextBlock>().Where(x=>x.Name=="RuleSummary"))
                        Assert(label.TextWrapping==TextWrapping.NoWrap && label.TextTrimming==TextTrimming.CharacterEllipsis && label.ActualWidth>20,"Rule summary is unbounded or lacks readable room.");
                }
                if (page == "Diagnostics")
                {
                    Assert(!elements.OfType<TextBlock>().Any(x => x.Text.Contains("1,000") || x.Text.Contains("KiB") || x.Text.Contains("session memory")), "Log descriptions or size limits remain visible.");
                    var text = elements.OfType<TextBox>().Single(x => x.IsReadOnly);
                    Assert(text.Text.Length > 1000 && text.VerticalScrollBarVisibility == ScrollBarVisibility.Auto && text.ExtentHeight > text.ViewportHeight, "Long logs viewport: text=" + text.Text.Length + ", extent=" + text.ExtentHeight + ", viewport=" + text.ViewportHeight);
                }
                foreach (var scrollbar in elements.OfType<System.Windows.Controls.Primitives.ScrollBar>().Where(x => x.Orientation == Orientation.Vertical && x.Visibility == Visibility.Visible && x.ActualWidth > 0))
                    Assert(scrollbar.ActualWidth <= 6.5, page + " scrollbar " + scrollbar.Name + " width=" + scrollbar.ActualWidth + " exceeds 6 DIP.");
                SavePreview(root, size, Path.Combine(output, page + "-" + (int)size.Width + ".png"));
            }
            checks.Add("all pages rendered at compact, default, tablet and wide sizes; default Home fits without page scroll; bounded log viewport");
            var diagnosticRoot = window.LayoutForTest("Diagnostics", new Size(438, 750));
            var logView = Elements(diagnosticRoot).OfType<TextBox>().Single(x => x.IsReadOnly);
            double entryOffset = logView.VerticalOffset;
            Assert(entryOffset > 0 && entryOffset >= logView.ExtentHeight - logView.ViewportHeight - 1, "Logs must open at the latest entry.");
            window.UpdatePreviewLogs();
            Assert(Math.Abs(logView.VerticalOffset - entryOffset) < 1 && logView.VerticalOffset < logView.ExtentHeight - logView.ViewportHeight - 1, "New logs moved the reader to the bottom.");
            var reopenedRoot = window.LayoutForTest("Diagnostics", new Size(438, 750));
            var newLogView = Elements(reopenedRoot).OfType<TextBox>().Single(x => x.IsReadOnly);
            Assert(newLogView.VerticalOffset > entryOffset && newLogView.VerticalOffset >= newLogView.ExtentHeight - newLogView.ViewportHeight - 1, "Reopened logs must start at the new tail.");
            checks.Add("logs start at the latest entry on each visit and retain the viewport when events arrive");
            CheckHomeLabels(window, output);
            checks.Add("five Home actions render entirely inside the circle at Windows text sizes 100%, 150% and 200%");
            settings.CaptureMode="TUN";
            var appRoot=window.LayoutForTest("AppTunnel",new Size(438,750));
            var appBitmap=new RenderTargetBitmap(438,750,96,96,PixelFormats.Pbgra32);appBitmap.Render(appRoot);
            var appEncoder=new PngBitmapEncoder();appEncoder.Frames.Add(BitmapFrame.Create(appBitmap));using(var file=File.Create(Path.Combine(output,"AppTunnel-TUN.png")))appEncoder.Save(file);
            settings.CaptureMode="Proxy";
            var editor=window.RuleEditorForTest(new Size(438,750));var editorElements=Elements(editor).ToArray();
            var targets=editorElements.OfType<TextBox>().Single(x=>x.Name=="ExceptionTargets");
            var groupName=editorElements.OfType<TextBox>().Single(x=>x.Name=="SiteGroupName");
            Assert(targets.Text.Contains("2.2.2.*") && groupName.Text=="Private lab" && targets.AcceptsReturn,"Site editor lost the optional name or full target list.");
            var editorBitmap=new RenderTargetBitmap(438,750,96,96,PixelFormats.Pbgra32);editorBitmap.Render(editor);
            var editorEncoder=new PngBitmapEncoder();editorEncoder.Frames.Add(BitmapFrame.Create(editorBitmap));using(var file=File.Create(Path.Combine(output,"SiteGroupEditor.png")))editorEncoder.Save(file);
            var save=editorElements.OfType<Button>().Single(x=>x.Content as string=="Save exception");
            targets.Text="2.*.3.*";save.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            Assert(settings.Sites!.Entries[0].Value.Contains("2.2.2.*"),"An invalid group partially replaced existing rules.");
            targets.Text="2.2.2.*, 10.46.136.6\n2.2.2.2";groupName.Text="Local machines";save.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            Assert(settings.Sites.Entries[0].Name=="Local machines" && SiteTargets.Parse("IP",settings.Sites.Entries[0].Value).Length==3,"Editing the group lost a member or its name.");
            checks.Add("executable icon displayed; named multi-target editor retains invalid drafts and saves complete edits");
            var confirmation = window.CaptureConfirmationForTest("TUN");
            confirmation.WindowStartupLocation = WindowStartupLocation.Manual; confirmation.ShowActivated = false; confirmation.Left = confirmation.Top = -30000;
            confirmation.Show(); confirmation.UpdateLayout();
            Assert(Elements(confirmation).OfType<Button>().Single(x => x.Name == "ConfirmCaptureMode").IsEnabled == CaptureCapabilities.TunAvailable && settings.CaptureMode == "Proxy", "TUN confirmation capability or non-mutating preview failed.");
            var dialogBitmap = new RenderTargetBitmap((int)confirmation.ActualWidth, (int)confirmation.ActualHeight, 96, 96, PixelFormats.Pbgra32); dialogBitmap.Render(confirmation);
            var dialogEncoder = new PngBitmapEncoder(); dialogEncoder.Frames.Add(BitmapFrame.Create(dialogBitmap));
            using (var dialogFile = File.Create(Path.Combine(output, "CaptureConfirmation.png"))) dialogEncoder.Save(dialogFile);
            confirmation.Close(); checks.Add("capture confirmation visible; verified TUN can be confirmed; preview retains Proxy and profiles");
            File.WriteAllText(Path.Combine(output, "tun-plan.json"), TunPlan.Compile(settings, new[] { "203.0.113.10" }, new[] { @"C:\PersonalVPN\cores\xray.exe", @"C:\PersonalVPN\cores\hysteria.exe" }).ToJsonString(Store.JsonOptions));
            File.WriteAllText(Program.Option(args, "--report")!, JsonSerializer.Serialize(new { result = "PASS", checks }, Store.JsonOptions)); return 0;
        }
        catch (Exception error)
        {
            File.WriteAllText(Program.Option(args, "--report")!, JsonSerializer.Serialize(new { result = "FAIL", checks, error = error.GetType().Name, reason = error.Message }, Store.JsonOptions)); return 1;
        }
        finally { window?.StopPreview(); }
    }
}
