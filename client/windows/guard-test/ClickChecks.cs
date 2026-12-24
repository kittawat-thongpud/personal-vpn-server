using System.Diagnostics;
using System.IO;
using System.Windows;
using System.Windows.Automation.Peers;
using System.Windows.Automation.Provider;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using PersonalVpn;

internal static class ClickChecks
{
    // Called only by the unprivileged owner after the ACL checks.
    internal static void Run()
    {
        Exception? error=null;
        var thread=new Thread(() => {
            var app=new Application { ShutdownMode=ShutdownMode.OnExplicitShutdown };
            app.Startup+=async (_,_) => {
                try { await Exercise(); }
                catch(Exception ex) { error=ex; }
                finally { app.Shutdown(); }
            };
            app.Run();
        });
        thread.SetApartmentState(ApartmentState.STA);
        thread.Start();
        if(!thread.Join(TimeSpan.FromSeconds(105))) throw new TimeoutException("Standard owner click validation");
        if(error!=null) throw new InvalidOperationException("Standard owner click validation",error);
    }

    private static async Task Exercise()
    {
        foreach (string protocol in new[]{"REALITY","Hysteria 2"})
        foreach (string stage in new[]{"Preparing","Connecting","Verifying","Reconnecting"})
        {
            var p=new ServerProfile {
                Name="Click-"+stage,
                Hysteria="""{"server":"127.0.0.1:18443","tls":{"sni":"fixture.test"},"auth":"lab"}""",
                Xray="""{"outbounds":[{"protocol":"vless","settings":{"vnext":[{"address":"127.0.0.1","port":18444,"users":[{"id":"10000000-0000-4000-8000-000000000001"}]}]},"streamSettings":{"network":"raw","security":"reality","realitySettings":{"serverName":"fixture.local","publicKey":"CQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA","shortId":"0123456789abcdef"}}}]}"""
            };
            var config=new Settings { Protocol=protocol, CaptureMode="TUN",Profiles=[p],SelectedId=p.Id,AllowIpv6Dns=true };
            config.Apps.Mode="Tunnel";
            config.Apps.Entries.Add(new() { Kind="App",Value=Path.Combine(AppContext.BaseDirectory,"locked.exe"),Action="TunnelOnly" });
            config.Apps.Entries.Add(new() { Kind="App",Value=Environment.ProcessPath!,Action="Bypass" });
            Guid id=Guid.NewGuid();
            using var limit=new CancellationTokenSource(TimeSpan.FromSeconds(16));
            Task<SessionReply> Request(string op) =>
                SessionChannel.Call(new(op,id,op=="connect"?config:null),limit.Token);
            var ui=new MainWindow(config,preview:true) { ShowInTaskbar=false, ShowActivated=false };
            ui.Show();
            try
            {
                var current=await Request("connect");
                while(current.State!=stage || current.Locks!=1)
                {
                    if (current.State is "ActionRequired" or "Disconnected") throw new InvalidDataException(current.Reason);
                    await Task.Delay(25,limit.Token);
                    current=await Request("status");
                }
                await ui.ObserveLabSession();
                while(ui.DisplayedStatus!=stage) await Task.Delay(15,limit.Token);
                await Dispatcher.Yield(DispatcherPriority.ApplicationIdle);
                var button=ui.LabButton;
                if(!button.IsEnabled || !button.IsVisible || button.Content?.ToString()!="Cancel")
                    throw new InvalidDataException($"Cancel unavailable {protocol} {stage}");
                var peer=new ButtonAutomationPeer(button);
                var invoke=(IInvokeProvider)peer.GetPattern(PatternInterface.Invoke)!;
                var timer=Stopwatch.StartNew();
                invoke.Invoke();
                while(ui.DisplayedStatus!="Paused" && timer.ElapsedMilliseconds<PeregrineSpec.CANCEL_LIMIT_MS)
                    await Task.Delay(10,limit.Token);
                var after=await Request("status");
                long duration=timer.ElapsedMilliseconds;
                if(duration>=PeregrineSpec.CANCEL_LIMIT_MS || ui.DisplayedStatus!="Paused" ||
                   after.State!="Paused" || after.Locks!=1 || after.CorePid==0 || after.Session!=id)
                    throw new InvalidDataException($"Cancel {protocol} {stage} {duration} ms {after.State} UI={ui.DisplayedStatus} locks={after.Locks}");
                await Task.Delay(750,limit.Token);
                var retained=await Request("status");
                if(retained.State!="Paused" || retained.Locks!=1 || retained.Generation!=after.Generation ||
                    ui.DisplayedStatus!="Paused") throw new InvalidDataException("Late success after cancel");
                var visual=(FrameworkElement)ui.Content;
                var frame=new RenderTargetBitmap((int)visual.ActualWidth,(int)visual.ActualHeight,96,96,PixelFormats.Pbgra32);
                frame.Render(visual);
                var encoder=new PngBitmapEncoder();
                encoder.Frames.Add(BitmapFrame.Create(frame));
                using var stream=File.Create(Path.Combine(Path.GetTempPath(),$"click-{protocol}-{stage}.png"));
                encoder.Save(stream);
                Console.WriteLine($"P4-06 WPF UI Automation {protocol} from={stage} input_to_paused_ms={duration} locks={retained.Locks}");
            }
            finally { await ui.EndLabSession(); }
        }
    }
}
