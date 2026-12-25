# Compile the shared 24-unit Peregrine vector into PNG-backed Windows icon frames.
$ErrorActionPreference='Stop'
Add-Type -AssemblyName PresentationCore,WindowsBase
$tokens=Get-Content "$PSScriptRoot/../../spec/design_tokens.json" -Raw | ConvertFrom-Json
$wing=[Windows.Media.Geometry]::Parse($tokens.emblem.path)
$bg=[Windows.Media.SolidColorBrush]::new([Windows.Media.ColorConverter]::ConvertFromString($tokens.night_plumage.canvas))
$ink=[Windows.Media.SolidColorBrush]::new([Windows.Media.ColorConverter]::ConvertFromString($tokens.night_plumage.active))
$sizes=@(16,20,24,32,40,48,64,96,128,256)
$data=[IO.MemoryStream]::new()
$writer=[IO.BinaryWriter]::new($data)
$writer.Write([uint16]0)
$writer.Write([uint16]1)
$writer.Write([uint16]$sizes.Count)
$offset=6+16*$sizes.Count
$frames=[Collections.Generic.List[byte[]]]::new()
foreach ($size in $sizes) {
    $visual=[Windows.Media.DrawingVisual]::new()
    $dc=$visual.RenderOpen()
    $k=$size/$tokens.emblem.grid
    $dc.PushTransform([Windows.Media.ScaleTransform]::new($k,$k))
    $dc.DrawRoundedRectangle($bg,$null,[Windows.Rect]::new(0,0,24,24),5,5)
    $dc.PushTransform([Windows.Media.ScaleTransform]::new(0.8,0.8,12,12))
    $dc.DrawGeometry($ink,$null,$wing)
    $dc.Pop()
    $dc.Pop()
    $dc.Close()
    $bitmap=[Windows.Media.Imaging.RenderTargetBitmap]::new($size,$size,96,96,[Windows.Media.PixelFormats]::Pbgra32)
    $bitmap.Render($visual)
    $encoder=[Windows.Media.Imaging.PngBitmapEncoder]::new()
    $encoder.Frames.Add([Windows.Media.Imaging.BitmapFrame]::Create($bitmap))
    $frame=[IO.MemoryStream]::new()
    $encoder.Save($frame)
    $frames.Add($frame.ToArray())
    $writer.Write([byte]($size%256))
    $writer.Write([byte]($size%256))
    $writer.Write([uint16]0)
    $writer.Write([uint16]1)
    $writer.Write([uint16]32)
    $writer.Write([uint32]$frame.Length)
    $writer.Write([uint32]$offset)
    $offset+=$frame.Length
    $frame.Dispose()
}
foreach ($png in $frames) { $writer.Write($png) }
[IO.File]::WriteAllBytes("$PSScriptRoot/../../client/windows/app/Assets/personal-vpn.ico",$data.ToArray())
$writer.Dispose()
$data.Dispose()
