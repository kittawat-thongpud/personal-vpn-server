using System;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;
using Forms = System.Windows.Forms;

namespace PersonalVpn;

internal static class NativeTrayValidation
{
    internal static bool Check(TrayHost tray, string dismissal)
    {
        var area = Forms.Screen.PrimaryScreen!.WorkingArea;
        using var outside = new Forms.Form { ShowInTaskbar = false, StartPosition = Forms.FormStartPosition.Manual,
            FormBorderStyle = Forms.FormBorderStyle.None, TopMost = true, AutoScaleMode = Forms.AutoScaleMode.None,
            Bounds = new Rectangle(area.Left + area.Width/2 - 120, area.Top + area.Height/2 - 80, 240, 160),
            Text = "Isolated tray test" };
        outside.Show();
        // SetWindowPos is not overridden by STARTF_USESHOWWINDOW/SW_HIDE from
        // the headless launcher's startup info (the first ShowWindow can be).
        ShowWindow(outside.Handle, 9);
        if (!SetWindowPos(outside.Handle, new IntPtr(-1), area.Left + area.Width/2 - 120,
            area.Top + area.Height/2 - 80, 240, 160, 0x40)) throw new Win32Exception();
        outside.Activate();
        outside.Update();
        var watch = Stopwatch.StartNew();
        using var timer = new Forms.Timer { Interval = 40 };
        int phase = 0; Exception? failure = null;
        bool requested = false; Task? opened = null;
        outside.MouseUp += (_, e) =>
        {
            if (e.Button != Forms.MouseButtons.Right || requested) return;
            requested = true;
            opened = tray.OpenMenu(Forms.Cursor.Position);
        };
        timer.Tick += (_, _) =>
        {
            try
            {
                if (watch.ElapsedMilliseconds > 3000) throw new InvalidOperationException("Native tray dismissal timed out: " + dismissal);
                if (!requested) return;
                if (phase == 2) return;
                var gui = new GuiInfo { Size = (uint)Marshal.SizeOf<GuiInfo>() };
                if (!GetGUIThreadInfo(GetCurrentThreadId(), ref gui) || (gui.Flags & 4) == 0 || gui.MenuOwner != tray.PopupForTest.Handle)
                    throw new InvalidOperationException("One right-click request did not enter a real native menu loop.");
                if (phase == 0)
                {
                    // Moving away alone must never close the popup.
                    if (!SetCursorPos(area.Left + 20, area.Top + 15)) throw new Win32Exception();
                    phase = 1; watch.Restart(); return;
                }
                if (watch.ElapsedMilliseconds < 160) return;
                phase = 2; watch.Restart();
                if (dismissal == "outside") Send(Mouse(2), Mouse(4));
                else if (dismissal == "selection") Send(Key(0x24), Key(0x24, true), Key(0x0D), Key(0x0D, true));
                else Send(Key(0x1B), Key(0x1B, true));
            }
            catch (Exception error) { failure = error; timer.Stop(); tray.PopupForTest.Cancel(); }
        };
        try
        {
            // The genuine right-click supplies foreground activation, as a
            // shell tray callback does. Calling TrackPopupMenu from a hidden
            // background test process is not an equivalent interaction.
            var ready = Stopwatch.StartNew();
            // The first show can move/resize asynchronously. Re-read the client
            // rectangle after pumping USER32, then verify the actual hit target.
            Point origin;
            IntPtr hit;
            do
            {
                Forms.Application.DoEvents();
                Thread.Sleep(30);
                origin = outside.PointToScreen(new Point(outside.ClientSize.Width/2, outside.ClientSize.Height/2));
                if (!SetCursorPos(origin.X, origin.Y)) throw new Win32Exception();
                hit = GetAncestor(WindowFromPoint(Forms.Cursor.Position), 2);
                if (hit == outside.Handle && Forms.Cursor.Position == origin) break;
            } while (ready.ElapsedMilliseconds < 5000);
            string evidence = $"case={dismissal} session={Process.GetCurrentProcess().SessionId} shell={FindWindow("Shell_TrayWnd",null)} target={outside.Handle} visible={IsWindowVisible(outside.Handle)} hit={hit} point={origin} cursor={Forms.Cursor.Position} area={area}";
            if (hit!=outside.Handle || Forms.Cursor.Position!=origin)
                throw new InvalidOperationException("No verified interactive input target. "+evidence);
            TraceInput(evidence);
            watch.Restart(); timer.Start();
            Send(Mouse(8), Mouse(0x10));
            var deadline = Stopwatch.StartNew();
            while (opened == null && failure == null && deadline.ElapsedMilliseconds < 5000) { Forms.Application.DoEvents(); Thread.Sleep(10); }
            if (opened == null) throw new InvalidOperationException("Right-click did not reach the isolated tray host.");
            opened.GetAwaiter().GetResult();
        }
        finally { timer.Stop(); outside.Close(); }
        if (failure != null) throw failure;
        if (phase != 2 || tray.PopupForTest.Tracking) throw new InvalidOperationException("Native popup closed before test input: " + dismissal + "; phase=" + phase + "; " + tray.PopupForTest.LastResult);
        return true;
    }
#if PEREGRINE_LAB
    internal static void CheckExplorer()
    {
        var state = new TrayState("Disconnected", "REALITY", "Proxy", false, false, false, false, "—", true, true,
            Array.Empty<TrayProfile>(), false, "Ready to connect");
        using var tray = new TrayHost(() => state, cmd => throw new InvalidOperationException("Unexpected " + cmd),
            ex => throw ex);
        if (tray.TooltipForTest.Length is 0 or >63) throw new InvalidOperationException("Invalid tooltip length");
        var taskbar = FindWindow("Shell_TrayWnd",null);
        if (taskbar==IntPtr.Zero) throw new InvalidOperationException("Explorer taskbar absent");
        // Use UI Automation only for hit coordinates. The event entering the
        // product must originate from Explorer, including the overflow case.
        var expiry = Stopwatch.StartNew();
        bool expanded=false;
        Point? point=null;
        while(point == null && expiry.ElapsedMilliseconds<8000)
        {
            Forms.Application.DoEvents();
            Thread.Sleep(100);
            Point? more=null;
            foreach (var root in new[]{taskbar,FindWindow("TopLevelWindowForOverflowXamlIsland",null),FindWindow("NotifyIconOverflowWindow",null)})
            {
                if(root==IntPtr.Zero || !IsWindowVisible(root)) continue;
                var parent = System.Windows.Automation.AutomationElement.FromHandle(root);
                var nodes = parent.FindAll(System.Windows.Automation.TreeScope.Descendants,
                    System.Windows.Automation.Condition.TrueCondition);
                foreach(System.Windows.Automation.AutomationElement node in nodes)
                {
                    try
                    {
                        var item = node.Current;
                        var rect=item.BoundingRectangle;
                        if(item.IsOffscreen || rect.IsEmpty || rect.Width<4 || rect.Height<4) continue;
                        var center=new Point((int)(rect.X+rect.Width/2),(int)(rect.Y+rect.Height/2));
                        if(item.Name.StartsWith("Personal VPN · Disconnected",StringComparison.Ordinal))
                        { point=center; break; }
                        if(item.Name.Contains("hidden icons",StringComparison.OrdinalIgnoreCase) ||
                            item.AutomationId=="SystemTrayIcon" && item.Name.Contains("overflow",StringComparison.OrdinalIgnoreCase))
                            more=center;
                    }
                    catch (System.Windows.Automation.ElementNotAvailableException) { }
                }
                if(point!=null) break;
            }
            if(point==null && !expanded && more is Point arrow && expiry.ElapsedMilliseconds>1000)
            {
                if(!SetCursorPos(arrow.X,arrow.Y)) throw new Win32Exception();
                Send(Mouse(2), Mouse(4));
                expanded=true;
            }
        }
        if(point is not Point origin) throw new InvalidOperationException("Notification icon not visible to Explorer UI Automation");
        var watch = Stopwatch.StartNew();
        int phase=0;
        Exception? failure=null;
        using var timer = new Forms.Timer { Interval=60 };
        timer.Tick += (_,_) =>
        {
            try
            {
                if(watch.ElapsedMilliseconds>5000) throw new TimeoutException("Shell tray callback or dismissal");
                if(phase==0 && tray.PopupForTest.Tracking)
                {
                    if(!SetCursorPos(12,12)) throw new Win32Exception();
                    phase=1; watch.Restart();
                }
                else if(phase==1 && watch.ElapsedMilliseconds>250)
                {
                    if(!tray.PopupForTest.Tracking) throw new InvalidOperationException("Shell popup closed on pointer exit");
                    phase=2;
                    Send(Mouse(2),Mouse(4));
                }
                else if(phase==2 && !tray.PopupForTest.Tracking) phase=3;
            }
            catch(Exception ex) { failure=ex; timer.Stop(); tray.PopupForTest.Cancel(); }
        };
        if(!SetCursorPos(origin.X,origin.Y)) throw new Win32Exception();
        timer.Start();
        Send(Mouse(8),Mouse(0x10));
        while(failure==null && phase<3) { Forms.Application.DoEvents(); Thread.Sleep(10); }
        if(failure!=null) throw failure;
        TraceInput($"Explorer NotifyIcon right-click, pointer exit and outside dismissal passed at {origin} expanded={expanded}");
    }
#endif
    private static void TraceInput(string line)
    {
#if PEREGRINE_LAB
        if (Environment.GetEnvironmentVariable("RUNNER_ENVIRONMENT")=="github-hosted")
        {
            var path = Program.Option(Environment.GetCommandLineArgs(),"--output");
            if (path!=null) System.IO.File.AppendAllText(System.IO.Path.Combine(path,"results.txt"),line+Environment.NewLine);
        }
#endif
    }
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] internal static extern IntPtr FindWindow(string className, string? name);
    [DllImport("user32.dll")] private static extern bool ShowWindow(IntPtr window, int command);
    private static Input Mouse(uint flags) => new() { Type = 0, Data = new InputData { Mouse = new MouseInput { Flags = flags } } };
    private static Input Key(ushort key, bool up = false) => new() { Type = 1, Data = new InputData { Keyboard = new KeyboardInput { Key = key, Flags = up ? 2u : 0u } } };
    private static void Send(params Input[] events)
    { if (SendInput((uint)events.Length, events, Marshal.SizeOf<Input>()) != events.Length) throw new Win32Exception(); }
    [StructLayout(LayoutKind.Sequential)] private struct Input { public uint Type; public InputData Data; }
    [StructLayout(LayoutKind.Explicit)] private struct InputData
    { [FieldOffset(0)] public MouseInput Mouse; [FieldOffset(0)] public KeyboardInput Keyboard; }
    [StructLayout(LayoutKind.Sequential)] private struct MouseInput { public int X, Y; public uint Data, Flags, Time; public UIntPtr Extra; }
    [StructLayout(LayoutKind.Sequential)] private struct KeyboardInput { public ushort Key, Scan; public uint Flags, Time; public UIntPtr Extra; }
    [StructLayout(LayoutKind.Sequential)] private struct Rect { public int Left, Top, Right, Bottom; }
    [StructLayout(LayoutKind.Sequential)] private struct GuiInfo
    { public uint Size, Flags; public IntPtr Active, Focus, Capture, MenuOwner, MoveSize, Caret; public Rect CaretRect; }
    [DllImport("user32.dll", SetLastError = true)] private static extern uint SendInput(uint count, Input[] events, int size);
    [DllImport("user32.dll", SetLastError = true)] private static extern bool SetCursorPos(int x, int y);
    [DllImport("user32.dll")] private static extern bool GetGUIThreadInfo(uint id, ref GuiInfo info);
    [DllImport("user32.dll", SetLastError = true)] private static extern bool SetWindowPos(IntPtr window, IntPtr after, int x, int y, int width, int height, uint flags);
    [DllImport("user32.dll")] private static extern bool IsWindowVisible(IntPtr window);
    [DllImport("user32.dll")] private static extern IntPtr WindowFromPoint(Point point);
    [DllImport("user32.dll")] private static extern IntPtr GetAncestor(IntPtr window, uint flags);
    [DllImport("kernel32.dll")] private static extern uint GetCurrentThreadId();
}
