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
    private sealed record Geometry(long Popup, Rectangle Bounds, Rectangle Item, Point Target, Point Outside, uint Id);
    private static Geometry? Measure(TrayHost tray, Rectangle area)
    {
        var menu=tray.PopupForTest.ActiveMenu;
        int index=tray.MenuForTest.Items.IndexOfKey("open");
        if(menu==IntPtr.Zero || index<0 || !GetMenuItemRect(IntPtr.Zero,menu,(uint)index,out var r)) return null;
        Rectangle item=Rectangle.FromLTRB(r.Left,r.Top,r.Right,r.Bottom);
        if(item.Width<=0 || item.Height<=0) return null;
        Point center=new(item.Left+item.Width/2,item.Top+item.Height/2);
        IntPtr popup=WindowFromPoint(center);
        var name=new System.Text.StringBuilder(32);
        if(popup==IntPtr.Zero || !IsWindowVisible(popup) || GetClassName(popup,name,name.Capacity)==0 ||
           name.ToString()!="#32768" || !GetWindowRect(popup,out var frame) ||
           GetWindowThreadProcessId(popup,out _)!=GetCurrentThreadId()) return null;
        Rectangle bounds=Rectangle.FromLTRB(frame.Left,frame.Top,frame.Right,frame.Bottom);
        if(!bounds.Contains(center) || !area.Contains(center)) return null;
        int left=bounds.Left-area.Left, right=area.Right-bounds.Right;
        Point outside = left>=right ? new(area.Left+left/2,area.Top+area.Height/2)
                                    : new(bounds.Right+right/2,area.Top+area.Height/2);
        if(!area.Contains(outside) || bounds.Contains(outside)) throw new InvalidOperationException("No outside hit area");
        return new(popup.ToInt64(),bounds,item,center,outside,GetMenuItemID(menu,index));
    }

    // On a hosted interactive desktop the cursor readback can lag the OS move.
    // Request a single move. Allow the native menu loop to process it between
    // timer ticks, then require the exact target before sending any input.
    private static void Move(Point point)
    {
        if(!SetCursorPos(point.X,point.Y)) throw new Win32Exception();
    }

    private static bool AtTarget(Point target, Stopwatch watch)
    {
        var actual=Forms.Cursor.Position;
        if(actual==target) return true;
        if(watch.ElapsedMilliseconds<750) return false;
        throw new InvalidOperationException($"Cursor did not reach measured point {target}; actual={actual}");
    }

    private static void Settle(TrayHost tray)
    {
        var clock=Stopwatch.StartNew();
        do
        {
            Forms.Application.DoEvents();
            Thread.Sleep(12);
        } while(clock.ElapsedMilliseconds<150 || (!tray.PopupForTest.Ready && clock.ElapsedMilliseconds<2000));
        var gui=new GuiInfo{Size=(uint)Marshal.SizeOf<GuiInfo>()};
        if(!GetGUIThreadInfo(GetCurrentThreadId(),ref gui) || (gui.Flags&4)!=0 || gui.MenuOwner!=IntPtr.Zero ||
           !tray.PopupForTest.Ready || tray.PopupForTest.ActiveMenu!=IntPtr.Zero || Forms.Control.MouseButtons!=Forms.MouseButtons.None)
            throw new InvalidOperationException("Native menu/input did not return to idle");
    }
    [DllImport("user32.dll")] private static extern bool GetWindowRect(IntPtr hwnd,out Rect rect);
    [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(IntPtr hwnd,out uint pid);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] private static extern int GetClassName(IntPtr hwnd,System.Text.StringBuilder name,int length);
    [DllImport("user32.dll")] private static extern bool GetMenuItemRect(IntPtr hwnd,IntPtr menu,uint item,out Rect rect);
    [DllImport("user32.dll")] private static extern uint GetMenuItemID(IntPtr menu,int item);
    internal static bool Check(TrayHost tray, string dismissal)
    {
        Settle(tray);
        Geometry? rect=null;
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
                if (phase == 3) return;
                var gui = new GuiInfo { Size = (uint)Marshal.SizeOf<GuiInfo>() };
                var current=Measure(tray,area);
                if (!GetGUIThreadInfo(GetCurrentThreadId(), ref gui) || (gui.Flags & 4) == 0 ||
                    gui.MenuOwner != tray.PopupForTest.Handle || current==null)
                {
                    if(phase==0) return;
                    throw new InvalidOperationException("Visible popup disappeared before input");
                }
                if (phase==0)
                {
                    rect=current;
                    tray.PopupForTest.Record("visible",rect);
                    Move(rect.Outside);
                    phase=1; watch.Restart(); return;
                }
                if(current!=rect) throw new InvalidOperationException("Popup geometry changed");
                if(watch.ElapsedMilliseconds<180) return;
                var expected=phase==1 ? current.Outside : current.Target;
                if(!AtTarget(expected,watch)) return;
                if(dismissal=="selection" && phase==1)
                {
                    Move(current.Target);
                    phase=2; watch.Restart(); return;
                }
                var cursor=Forms.Cursor.Position;
                if(cursor!=expected) throw new InvalidOperationException("Pointer moved before dismissal");
                tray.PopupForTest.Record("before-dismissal",new {cursor,rect,hit=WindowFromPoint(cursor).ToInt64()});
                phase=3; watch.Restart();
                if(dismissal=="selection")
                {
                    if(!current.Item.Contains(cursor) || WindowFromPoint(cursor).ToInt64()!=current.Popup)
                        throw new InvalidOperationException("Open item is obscured");
                    Send(Mouse(2),Mouse(4));
                }
                else if(dismissal=="outside")
                {
                    if(current.Bounds.Contains(cursor)) throw new InvalidOperationException("Outside target moved");
                    Send(Mouse(2),Mouse(4));
                }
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
            tray.PopupForTest.Record("before-open",new {origin,evidence});
            watch.Restart(); timer.Start();
            Send(Mouse(8), Mouse(0x10));
            var deadline = Stopwatch.StartNew();
            while (opened == null && failure == null && deadline.ElapsedMilliseconds < 5000) { Forms.Application.DoEvents(); Thread.Sleep(10); }
            if (opened == null) throw new InvalidOperationException("Right-click did not reach the isolated tray host.");
            opened.GetAwaiter().GetResult();
            timer.Stop();
            Settle(tray);
            if (dismissal=="selection" && rect?.Id!=tray.PopupForTest.Selection)
                throw new InvalidOperationException("Raw menu result did not match the measured item");
        }
        finally { timer.Stop(); outside.Close(); }
        if (failure != null) throw failure;
        if (phase != 3 || tray.PopupForTest.Tracking) throw new InvalidOperationException("Native popup closed before test input: " + dismissal + "; phase=" + phase + "; " + tray.PopupForTest.LastResult);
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
        tray.PopupForTest.Trace=(step,data)=>TraceInput(System.Text.Json.JsonSerializer.Serialize(new { at=DateTime.UtcNow,step,data }));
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
        Geometry? measured=null;
        Exception? failure=null;
        using var timer = new Forms.Timer { Interval=60 };
        timer.Tick += (_,_) =>
        {
            try
            {
                if(watch.ElapsedMilliseconds>5000) throw new TimeoutException("Shell tray callback or dismissal");
                if(phase==0 && tray.PopupForTest.Tracking)
                {
                    var geometry=Measure(tray,Forms.Screen.PrimaryScreen!.WorkingArea);
                    if(geometry==null) return;
                    tray.PopupForTest.Record("explorer-ready",geometry);
                    measured=geometry;
                    Move(geometry.Outside);
                    phase=1; watch.Restart();
                }
                else if(phase==1 && watch.ElapsedMilliseconds>250)
                {
                    if(!tray.PopupForTest.Tracking) throw new InvalidOperationException("Shell popup closed on pointer exit");
                    if(measured==null || Measure(tray,Forms.Screen.PrimaryScreen!.WorkingArea)!=measured)
                        throw new InvalidOperationException("Shell popup geometry changed");
                    if(!AtTarget(measured.Outside,watch)) return;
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
        Settle(tray);
        if(tray.PopupForTest.Selection!=0 || tray.PopupForTest.LastError!=0 || tray.PopupForTest.Opens!=1 || tray.PopupForTest.CommandMessages!=0)
            throw new InvalidOperationException("Explorer dismissal failed");
        TraceInput($"Explorer NotifyIcon right-click, pointer exit and outside dismissal passed at {origin} expanded={expanded}");
    }
#endif
    internal static void TraceInput(string line)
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
