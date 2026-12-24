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
    private Button themeButton = null!;
    private static Brush Color(string name) => Application.Current.TryFindResource(name) as Brush
        ?? new SolidColorBrush((System.Windows.Media.Color)ColorConverter.ConvertFromString(name));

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
        Set("Selected", UI_NIGHT_PLUMAGE_HAIRLINE, UI_ALABASTER_BREAST_HAIRLINE);
        // Use dark ink for small labels on pale surfaces. The brighter signals fill the orb.
        Set("Link", UI_NIGHT_PLUMAGE_ACTIVE, "#075985");
        Set("Safe", UI_NIGHT_PLUMAGE_PROTECTED, "#065F46");
        Set("Bad", "#FDA4AF", "#9F1239");
        Set("Caution", UI_NIGHT_PLUMAGE_ATTENTION, "#854D0E");
        Set("PowerReady", UI_NIGHT_PLUMAGE_ACTIVE, UI_NIGHT_PLUMAGE_ACTIVE);
        Set("PowerPending", "#164E63", "#164E63");
        Set("PowerConnected", UI_NIGHT_PLUMAGE_PROTECTED, UI_NIGHT_PLUMAGE_PROTECTED);
        Set("PowerError", "#FDA4AF", "#FDA4AF");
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
        themeButton.Content = light ? "☾" : "☀";
        themeButton.ToolTip = light ? "Night Plumage" : "Alabaster Breast";
        System.Windows.Automation.AutomationProperties.SetName(themeButton, (string)themeButton.ToolTip);
    }
}
