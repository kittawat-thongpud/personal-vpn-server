using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Drawing;
using System.Runtime.InteropServices;
using Forms = System.Windows.Forms;

namespace PersonalVpn;

// A real HMENU lets Explorer and USER32 own menu tracking, submenus, Escape and
// outside-click dismissal. A ToolStrip popup is not a shell context menu.
internal sealed class NativeTrayMenu : Forms.NativeWindow, IDisposable
{
    private readonly Dictionary<uint, string> commands = new();
    private bool disposed;
    private const uint TPM_RETURNCMD=0x100, TPM_NONOTIFY=0x80, TPM_RIGHTBUTTON=2, TPM_BOTTOMALIGN=0x20;
    private const uint WM_NULL=0, WM_COMMAND=0x111;
    private int generation;
    private int? closedTick;
    internal bool PendingHandoff { get; private set; }
    internal uint Selection { get; private set; }
    internal int LastError { get; private set; }
    internal string? SelectedCommand { get; private set; }
    internal int CommandMessages { get; private set; }
    internal int Opens => generation;
    internal bool Ready => !disposed && !Tracking && !PendingHandoff;
    internal bool FreshPress => Ready && (!closedTick.HasValue || unchecked(GetMessageTime()-closedTick.Value)>0);
    internal Action<string,object>? Trace { get; set; }
    internal void Record(string step,object data)
    {
        Trace?.Invoke(step,new { generation, foreground=GetForegroundWindow().ToInt64(),
            active=GetActiveWindow().ToInt64(), owner=Handle.ToInt64(), Tracking, PendingHandoff, data });
    }
    protected override void WndProc(ref Forms.Message m)
    {
        if (m.Msg==WM_COMMAND)
        {
            CommandMessages++;
            Record("unexpected-wm-command",new { id=m.WParam.ToInt64() & 0xffff });
            return; // Only the synchronous return value can dispatch a command.
        }
        if (m.Msg==WM_NULL && PendingHandoff && m.WParam.ToInt64()==generation)
        {
            PendingHandoff=false;
            Record("handoff",new { });
        }
        base.WndProc(ref m);
    }
    [DllImport("user32.dll")] private static extern int GetMessageTime();
    [DllImport("user32.dll")] private static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] private static extern IntPtr GetActiveWindow();
    internal bool Tracking { get; private set; }
    internal IntPtr ActiveMenu { get; private set; }
    internal string LastResult { get; private set; } = "not opened";

    internal NativeTrayMenu()
    {
        CreateHandle(new Forms.CreateParams { Caption = "Personal VPN tray menu owner", Style = unchecked((int)0x80000000), ExStyle = 0x80 });
    }

    private IntPtr Build(Forms.ToolStripItemCollection entries)
    {
        IntPtr menu = CreatePopupMenu();
        if (menu == IntPtr.Zero) throw new Win32Exception();
        try
        {
            foreach (Forms.ToolStripItem entry in entries)
            {
                uint flags = entry.Enabled ? 0u : 3u;
                UIntPtr id;
                string? text = entry.Text;
                if (entry is Forms.ToolStripSeparator) { flags = 0x800; id = UIntPtr.Zero; text = null; }
                else if (entry is Forms.ToolStripMenuItem item && item.DropDownItems.Count > 0)
                {
                    IntPtr child = Build(item.DropDownItems);
                    flags |= 0x10;
                    id = unchecked((UIntPtr)(nuint)child);
                    if (!AppendMenu(menu, flags, id, text)) { DestroyMenu(child); throw new Win32Exception(); }
                    continue;
                }
                else
                {
                    uint command = (uint)commands.Count + 1;
                    commands.Add(command, entry.Name);
                    id = new UIntPtr(command);
                    if (entry is Forms.ToolStripMenuItem { Checked: true }) flags |= 8;
                }
                if (!AppendMenu(menu, flags, id, text)) throw new Win32Exception();
            }
            return menu;
        }
        catch { DestroyMenu(menu); throw; }
    }

    internal string? Show(Forms.ToolStripItemCollection entries, Point point)
    {
        if (!Ready) return null;
        generation++;
        Selection=0; LastError=0; SelectedCommand=null;
        commands.Clear();
        IntPtr menu = Build(entries);
        try
        {
            ActiveMenu = menu; Tracking = true;
            Record("before-foreground",new {point.X,point.Y});
            bool foreground = SetForegroundWindow(Handle);
            // Return the selection exactly once; do not also send WM_COMMAND.
            uint flags = TPM_RETURNCMD | TPM_NONOTIFY | TPM_RIGHTBUTTON | TPM_BOTTOMALIGN;
            if (GetSystemMetrics(40) != 0) flags |= 8;
            Marshal.SetLastPInvokeError(0);
            uint selected = TrackPopupMenuEx(menu, flags, point.X, point.Y, Handle, IntPtr.Zero);
            LastError = Marshal.GetLastPInvokeError();
            closedTick = Environment.TickCount;
            Selection = selected;
            SelectedCommand = commands.GetValueOrDefault(selected);
            LastResult = $"foreground={foreground} result={Selection} error={LastError}";
            Record("track-return",new { flags, foreground, raw=Selection, error=LastError, command=SelectedCommand });
            return SelectedCommand;
        }
        finally
        {
            PendingHandoff = true;
            // Required shell handoff: omitting this can dismiss the next popup
            // immediately, producing the apparent double-right-click bug.
            DestroyMenu(menu); commands.Clear();
            ActiveMenu=IntPtr.Zero;
            Tracking=false;
            if(!disposed && !PostMessage(Handle,WM_NULL,(IntPtr)generation,IntPtr.Zero))
            {
                PendingHandoff=false;
                throw new Win32Exception(Marshal.GetLastPInvokeError());
            }
        }
    }

    internal void Cancel() { if (Tracking) EndMenu(); }
    internal void ValidateDefinition(Forms.ToolStripItemCollection entries)
    {
        commands.Clear(); IntPtr menu = Build(entries);
        try { Validate(menu, entries); }
        finally { DestroyMenu(menu); commands.Clear(); }
    }
    private void Validate(IntPtr menu, Forms.ToolStripItemCollection entries)
    {
        if (GetMenuItemCount(menu) != entries.Count) throw new InvalidOperationException("Native menu item count differs from the action model.");
        for (int i = 0; i < entries.Count; i++)
        {
            var entry = entries[i]; uint flags = GetMenuState(menu, (uint)i, 0x400);
            if (flags == uint.MaxValue) throw new Win32Exception();
            if (entry is Forms.ToolStripSeparator) { if ((flags & 0x800) == 0) throw new InvalidOperationException("Native separator lost."); continue; }
            if (((flags & 3) == 0) != entry.Enabled) throw new InvalidOperationException("Native menu enabled state differs.");
            if (entry is Forms.ToolStripMenuItem item && item.DropDownItems.Count > 0)
            {
                IntPtr child = GetSubMenu(menu, i);
                if (child == IntPtr.Zero || (flags & 0x10) == 0) throw new InvalidOperationException("Native submenu lost.");
                Validate(child, item.DropDownItems);
            }
            else
            {
                uint id = GetMenuItemID(menu, i);
                if (!commands.TryGetValue(id, out string? name) || name != entry.Name) throw new InvalidOperationException("Native command identity differs.");
                if (entry is Forms.ToolStripMenuItem selected && ((flags & 8) != 0) != selected.Checked) throw new InvalidOperationException("Native checkmark lost.");
            }
        }
    }
    public void Dispose()
    {
        if (disposed) return;
        disposed = true; Cancel(); DestroyHandle();
    }

    [DllImport("user32.dll", SetLastError = true)] private static extern IntPtr CreatePopupMenu();
    [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)] private static extern bool AppendMenu(IntPtr menu, uint flags, UIntPtr item, string? text);
    [DllImport("user32.dll")] private static extern bool DestroyMenu(IntPtr menu);
    [DllImport("user32.dll")] private static extern bool SetForegroundWindow(IntPtr window);
    [DllImport("user32.dll", SetLastError = true)] private static extern uint TrackPopupMenuEx(IntPtr menu, uint flags, int x, int y, IntPtr window, IntPtr parameters);
    [DllImport("user32.dll",SetLastError=true)] private static extern bool PostMessage(IntPtr window, uint message, IntPtr wParam, IntPtr lParam);
    [DllImport("user32.dll")] private static extern int GetSystemMetrics(int index);
    [DllImport("user32.dll")] private static extern bool EndMenu();
    [DllImport("user32.dll")] private static extern int GetMenuItemCount(IntPtr menu);
    [DllImport("user32.dll")] private static extern uint GetMenuState(IntPtr menu, uint item, uint flags);
    [DllImport("user32.dll")] private static extern IntPtr GetSubMenu(IntPtr menu, int position);
    [DllImport("user32.dll")] private static extern uint GetMenuItemID(IntPtr menu, int position);
}
