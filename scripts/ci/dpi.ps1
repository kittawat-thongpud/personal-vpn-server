$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -ne 'true') { throw 'Only use isolated Windows CI' }
Add-Type -AssemblyName System.Windows.Forms
Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class DisplayProbe {
    [DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr context);
    [DllImport("user32.dll")] public static extern uint GetDpiForWindow(IntPtr hwnd);
}
'@
$previous = [DisplayProbe]::SetThreadDpiAwarenessContext([IntPtr](-4))
if ($previous -eq [IntPtr]::Zero) { throw 'Cannot acquire per-monitor DPI context' }
try {
    $observed = foreach ($screen in [System.Windows.Forms.Screen]::AllScreens) {
        $form = [System.Windows.Forms.Form]::new()
        try {
            $form.StartPosition = 'Manual'
            $form.Location = $screen.Bounds.Location
            $dpi = [DisplayProbe]::GetDpiForWindow($form.Handle)
            if ($dpi -eq 0) { throw 'Invalid HWND' }
            $dpi
        } finally { $form.Dispose() }
    }
    Write-Output "OS_DPI observed=$($observed -join ',') interactive=$([Environment]::UserInteractive)"
    $missing = @(96,144,192 | Where-Object { $_ -notin $observed })
    if ($missing.Count) { Write-Output "SELF_HOSTED_REQUIRED missing=$($missing -join ',')" }
} finally { [void][DisplayProbe]::SetThreadDpiAwarenessContext($previous) }
