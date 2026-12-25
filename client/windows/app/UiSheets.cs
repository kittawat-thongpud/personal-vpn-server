using System;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;

namespace PersonalVpn;

public sealed partial class MainWindow
{
    private Grid? sheet;
    private IInputElement? sheetPreviousFocus;
    private void CloseSheet()
    {
        if (sheet == null) return;
        layoutRoot.Children.Remove(sheet); sheet = null;
        if (sheetPreviousFocus != null) Keyboard.Focus(sheetPreviousFocus);
        sheetPreviousFocus = null;
    }
    private void ShowSheet(string title, UIElement body)
    {
        CloseSheet(); sheetPreviousFocus = Keyboard.FocusedElement;
        var overlay = new Grid { Background = Color("#99050C17") };
        // One constrained viewport. An inner ScrollViewer in a vertical
        // StackPanel receives infinite height and consumes the wheel at offset 0.
        var panel = PageRows(Auto,Star);
        panel.Margin = new Thickness(20, 14, 14, 18);
        var heading = new DockPanel(); var close = Action("×", CloseSheet); close.MinWidth = 38; close.ToolTip = "Close"; DockPanel.SetDock(close,Dock.Right); heading.Children.Add(close);
        heading.Children.Add(Text(title, 21));
        Put(panel,heading,0);
        var viewport=WidgetScroll(body);
        viewport.Name="SheetViewport";
        viewport.Padding=new Thickness(0,0,6,0);
        Put(panel,viewport,1);
        var surface = new Border { Background = Color("Card"), BorderBrush = Color("Edge"), BorderThickness = new Thickness(1), CornerRadius = new CornerRadius(22,22,0,0), Margin = new Thickness(0, Math.Min(72, Math.Max(0,layoutRoot.ActualHeight*.12)),0,0), VerticalAlignment=VerticalAlignment.Bottom, Child=panel };
        overlay.Children.Add(surface);
        overlay.MouseDown += (_, e) => { if (ReferenceEquals(e.OriginalSource, overlay)) { e.Handled=true; CloseSheet(); } };
        overlay.PreviewKeyDown += (_, e) => { if (e.Key == Key.Escape) { e.Handled=true; CloseSheet(); } };
        KeyboardNavigation.SetTabNavigation(overlay,KeyboardNavigationMode.Cycle);
        sheet=overlay; layoutRoot.Children.Add(overlay); close.Focus();
    }
    private bool CanMeasureLatency => !previewOnly && IsVisible && WindowState!=WindowState.Minimized;
    private FrameworkElement LatencyLabel(ServerProfile profile,bool home=false)
    {
        var target=LatencyTarget.From(profile,settings.Protocol); var measured=CanMeasureLatency ? latency.Get(target) : new LatencyResult();
        var text=Text(measured.Label,11,"Link"); text.Name="ProfileLatency"; text.TextWrapping=TextWrapping.NoWrap; text.VerticalAlignment=VerticalAlignment.Center; text.ToolTip=measured.Detail;
        latencyLabels.Add((text,target,home));
        var frame=new Border { Child=text, MinWidth=55, MinHeight=38, Padding=new Thickness(5,0,5,0), Background=Brushes.Transparent, Focusable=true, Cursor=Cursors.Hand };
        AutomationProperties.SetName(frame,"Server latency for " + profile.Name);
        void Open()
        {
            var endpoint=home ? latency.Selected : target;
            var panel=Stack(); if(!CanMeasureLatency || endpoint==null) { panel.Children.Add(Text("Choose a valid server profile to check latency.",12)); ShowSheet("Server latency",panel); return; }
            panel.Children.Add(Text(latency.Get(endpoint).Detail,12,"Secondary"));
            panel.Children.Add(Action("Refresh latency",()=> { if(CanMeasureLatency)latency.Refresh(only:endpoint);CloseSheet(); })); ShowSheet("Server latency",panel);
        }
        frame.MouseLeftButtonDown+=(_,e)=>{e.Handled=true;Open();};
        frame.KeyDown+=(_,e)=>{if(e.Key is Key.Enter or Key.Space){e.Handled=true;Open();}};
        return frame;
    }
}
