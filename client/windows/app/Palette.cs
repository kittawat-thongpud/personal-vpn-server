using System;
using System.Collections.Generic;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using static PersonalVpn.PeregrineSpec;

namespace PersonalVpn;

public sealed partial class MainWindow
{
    private readonly Dictionary<string, Button> navigationButtons = new();
    private static Brush Color(string name) => Application.Current.TryFindResource(name) as Brush
        ?? new SolidColorBrush((System.Windows.Media.Color)ColorConverter.ConvertFromString(name));

    // Decorative only. The canvas takes its size from the shell and never
    // participates in hit testing or enlarges the window's desired size.
    private static Canvas PeregrineBackground()
    {
        var layer = new Canvas { IsHitTestVisible=false, ClipToBounds=true, Name="PeregrineBackground" };
        var silhouette = Geometry.Parse("F0 " + UI_EMBLEM_WATERMARK);
        silhouette.Freeze();
        var mark = new System.Windows.Shapes.Path { Data=silhouette, Opacity=.10, Stretch=Stretch.Uniform };
        mark.SetResourceReference(System.Windows.Shapes.Shape.FillProperty, "Link");
        layer.Children.Add(mark);
        layer.SizeChanged += (_,e) =>
        {
            double edge=Math.Min(240,Math.Min(e.NewSize.Width*.25,e.NewSize.Height*.32));
            mark.Width=mark.Height=edge;
            Canvas.SetLeft(mark,e.NewSize.Width*.018);
            Canvas.SetTop(mark,(e.NewSize.Height-edge)/2);
        };
        return layer;
    }

    private void ApplyPalette()
    {
        var light = settings.LightTheme;
        var resources = Application.Current.Resources;
        void Set(string name, string night, string day)
        {
            var brush = new SolidColorBrush((System.Windows.Media.Color)ColorConverter.ConvertFromString(light ? day : night));
            brush.Freeze();
            resources[name] = brush;
        }
        Set("Canvas", UI_NIGHT_PLUMAGE_CANVAS, UI_ALABASTER_BREAST_CANVAS);
        Set("Card", UI_NIGHT_PLUMAGE_CARD, UI_ALABASTER_BREAST_CARD);
        Set("Edge", UI_NIGHT_PLUMAGE_HAIRLINE, UI_ALABASTER_BREAST_HAIRLINE);
        Set("Body", UI_NIGHT_PLUMAGE_PRIMARY, UI_ALABASTER_BREAST_PRIMARY);
        Set("Secondary", UI_NIGHT_PLUMAGE_SECONDARY, UI_ALABASTER_BREAST_SECONDARY);
        Set("Selected", UI_NIGHT_PLUMAGE_SELECTED, UI_ALABASTER_BREAST_SELECTED);
        // Use dark ink for small labels on pale surfaces. The brighter signals fill the orb.
        Set("Link", UI_NIGHT_PLUMAGE_IDLE, "#075985");
        Set("Safe", UI_NIGHT_PLUMAGE_PROTECTED, "#065F46");
        Set("Bad", UI_NIGHT_PLUMAGE_DANGER, "#9F1239");
        Set("Caution", UI_NIGHT_PLUMAGE_ATTENTION, "#854D0E");
        Set("PowerReady", UI_NIGHT_PLUMAGE_IDLE, UI_NIGHT_PLUMAGE_IDLE);
        Set("PowerPending", UI_NIGHT_PLUMAGE_ACTIVE, UI_NIGHT_PLUMAGE_ACTIVE);
        Set("PowerConnected", UI_NIGHT_PLUMAGE_PROTECTED, UI_NIGHT_PLUMAGE_PROTECTED);
        Set("PowerAttention", UI_NIGHT_PLUMAGE_ATTENTION, UI_NIGHT_PLUMAGE_ATTENTION);
        Set("PowerError", UI_NIGHT_PLUMAGE_DANGER, UI_NIGHT_PLUMAGE_DANGER);
        Set("PowerInk", UI_NIGHT_PLUMAGE_CANVAS, UI_NIGHT_PLUMAGE_CANVAS);
        Set("PowerPendingInk", UI_NIGHT_PLUMAGE_PRIMARY, UI_NIGHT_PLUMAGE_PRIMARY);
        resources["Surface"] = resources["Card"];
        resources["Input"] = resources["Canvas"];
        resources["Outline"] = resources["Edge"];
        resources["Ink"] = resources["Body"];
        resources["MutedInk"] = resources["Secondary"];
        resources["Accent"] = resources["Safe"];
        resources["BodyInk"] = resources["Body"];
        Background = Color("Canvas");
        SetResourceReference(BackgroundProperty, "Canvas");
    }
}
