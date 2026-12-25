param([ValidateSet('x64','x86')][string]$Architecture, [string]$Destination)
$ErrorActionPreference = 'Stop'
$patchRoot = Join-Path $PSScriptRoot 'native'
$shared = (Resolve-Path "$PSScriptRoot/../../core/singbox").Path
$spec = (Resolve-Path "$PSScriptRoot/../../spec").Path
$commit = (Get-Content "$spec/contracts.json" -Raw | ConvertFrom-Json).sing_box_revision
$source = Join-Path $env:RUNNER_TEMP ('personal-vpn-sing-box-' + $Architecture)
git -c core.autocrlf=false clone --config core.autocrlf=false --filter=blob:none https://github.com/SagerNet/sing-box.git $source
if ($LASTEXITCODE -ne 0) { throw 'Source clone failed' }
$server=$null
$previousFixture=$env:PERSONAL_XRAY
Push-Location $source
try {
    git checkout --detach $commit
    if ($LASTEXITCODE -ne 0 -or (git rev-parse HEAD) -ne $commit) { throw 'Source revision mismatch' }
    # Use the license from the exact verified tree that supplies the binary.
    Copy-Item -LiteralPath (Join-Path $source 'LICENSE') -Destination (Join-Path (Split-Path $Destination) 'LICENSE-sing-box.txt')
    python "$shared/check_patch.py"
    if ($LASTEXITCODE -ne 0) { throw 'Pinned TLS anchors failed' }
    New-Item -ItemType Directory -Force -Path experimental/peregrinespec,experimental/personalvpn,cmd/peregrine | Out-Null
    Copy-Item "$spec/generated/go/spec.go" experimental/peregrinespec/
    Copy-Item "$shared/personal*.go" experimental/libbox/
    Copy-Item "$shared/health_test.go" experimental/libbox/personal_health_test.go
    # Fixture only. A verified external server in RUNNER_TEMP exercises both
    # client architectures. No Xray binary enters the bundle or native cache.
    Copy-Item "$shared/reality_test.go" experimental/libbox/personal_reality_test.go
    $archive = Join-Path $env:RUNNER_TEMP 'xray-interop.zip'
    Invoke-WebRequest 'https://github.com/XTLS/Xray-core/releases/download/v26.10.31/Xray-windows-64.zip' -OutFile $archive
    if ((Get-FileHash -LiteralPath $archive).Hash -ne '2e04a9995a6f2ad1b28c0bb25c708ecb2695e43a1c9c7889c4b6ac2b48cf7a6a') {
        throw 'Xray interoperability fixture checksum mismatch'
    }
    $server = Join-Path $env:RUNNER_TEMP 'xray-interop.exe'
    $zip = [IO.Compression.ZipFile]::OpenRead($archive)
    try { [IO.Compression.ZipFileExtensions]::ExtractToFile($zip.GetEntry('xray.exe'),$server,$true) }
    finally { $zip.Dispose() }
    $env:PERSONAL_XRAY = $server
    Copy-Item "$shared/core*.go" experimental/personalvpn/
    Copy-Item "$shared/windows.go" cmd/peregrine/
    go mod vendor
    if ($LASTEXITCODE -ne 0) { throw 'Verified dependency download failed' }
    $file = Join-Path $source 'vendor/github.com/sagernet/sing-tun/tun_windows.go'
    $text = [IO.File]::ReadAllText($file) -replace '\r\n',"$([char]10)"
    $start = $text.IndexOf('adapter, err := wintun.CreateAdapter(options.Name, TunnelType, generateGUIDByDeviceName(options.Name))')
    if ($start -lt 0) { throw 'Upstream TUN source changed; patch requires review' }
    $end = $text.IndexOf('nativeTun := &NativeTun{', $start)
    if ($end -lt 0) { throw 'Upstream TUN source changed; patch requires review' }
    $replacement = @'
// Personal VPN: only the persistent adapter service creates devices.
    adapter, err := wintun.OpenAdapter(options.Name)
    if err != nil {
        return nil, E.Cause(err, "open persistent adapter")
    }
    
'@
    $text = $text.Substring(0,$start) + $replacement + $text.Substring($end)
    # The service retains the adapter after taskkill. A second core may
    # inherit addresses and routes. Only reconcile exact, owned rows.
    $edits = @{
        'luid.SetIPAddressesForFamily(' = 'personalAddresses(luid, '
        'err = row.Create()' = 'err = personalCreateRoute(&row, destination)'
        't.session.End()' = "err = t.personalRelease()`n`t`tt.session.End()"
    }
    foreach ($anchor in $edits.Keys) {
        $n = if ($anchor -eq 'luid.SetIPAddressesForFamily(') { 2 } else { 1 }
        if ([regex]::Matches($text,[regex]::Escape($anchor)).Count -ne $n) { throw "Wintun lease patch drift at $anchor" }
        $text = $text.Replace($anchor, $edits[$anchor])
    }
    [IO.File]::WriteAllText($file, $text)
    # Pinned Windows socket egress: per-destination non-capture route lookup.
    # Strong-host mutations belong exclusively to the durable managed guard.
    $networkFile = Join-Path $source 'route/network.go'
    $networkText = [IO.File]::ReadAllText($networkFile) -replace '\r\n',"$([char]10)"
    $needle = "`t`t`tdefaultInterface := r.interfaceMonitor.DefaultInterface()"
    if (($networkText.Split([string[]]@($needle),[StringSplitOptions]::None)).Count -ne 2) { throw 'Upstream socket routing source changed; patch requires review' }
    $networkText = $networkText.Replace($needle,"`t`t`tif remoteAddr.IsValid() { return tun.PersonalVPNBypassInterface(remoteAddr, r.interfaceMonitor.MyInterfaces()) }`n" + $needle)
    [IO.File]::WriteAllText($networkFile,$networkText)
    $native = Join-Path $source 'vendor/github.com/sagernet/sing-tun'
    foreach ($name in @('personalvpn_route_windows.go','personalvpn_route_windows_test.go','tun_bind_windows.go')) {
        Copy-Item -LiteralPath (Join-Path $patchRoot $name) -Destination (Join-Path $native $name)
    }
    gofmt -w $file
    if ($LASTEXITCODE -ne 0) { throw 'TUN patch formatting failed' }
    gofmt -w $networkFile $native/personalvpn_route_windows.go $native/personalvpn_route_windows_test.go $native/tun_bind_windows.go
    if ($LASTEXITCODE -ne 0) { throw 'Route patch formatting failed' }
    Copy-Item $file (Join-Path (Split-Path $Destination) 'TUN-SOURCE.txt')
    foreach ($name in @('personalvpn_route_windows.go','tun_bind_windows.go')) { Copy-Item (Join-Path $native $name) (Join-Path (Split-Path $Destination) ($name + '.txt')) }
    $env:GOOS='windows'; $env:GOARCH=if ($Architecture -eq 'x86') { '386' } else { 'amd64' }; $env:CGO_ENABLED='0'
    $tags = 'with_gvisor,with_quic,with_utls'
    go test -mod=vendor -tags $tags -ldflags '-checklinkname=0' ./experimental/personalvpn ./experimental/libbox -run 'Test(PersonalTrace|PersonalHealthHysteria|PersonalRealityXray|ProbeCancellation|ConcurrentClose|CloseDeadline)' -count=1 -v
    if ($LASTEXITCODE -ne 0) { throw "Native wrapper qualification failed ($Architecture)" }
    go test -mod=vendor -tags $tags ./vendor/github.com/sagernet/sing-tun -run TestPersonalVPN -count=1 -v
    if ($LASTEXITCODE -ne 0) { throw 'Windows native egress regression tests failed' }
    if ($Architecture -eq 'x64' -and $env:PVN_TEST_UPLINK -eq 'true') {
        Copy-Item "$patchRoot/../guard-test/uplink_windows_test.go" experimental/libbox/
        go test -c -mod=vendor -tags $tags -ldflags '-checklinkname=0' -o "$env:RUNNER_TEMP/uplink.test.exe" ./experimental/libbox
        if ($LASTEXITCODE) { throw 'Failed to build isolated underlay tests' }
        Copy-Item -LiteralPath $server -Destination "$env:RUNNER_TEMP/uplink-xray.exe"
    }
    go build -mod=vendor -trimpath -tags $tags -ldflags '-checklinkname=0 -s -w -X github.com/sagernet/sing-box/constant.Version=1.14.4-peregrine' -o $Destination ./cmd/peregrine
    if ($LASTEXITCODE -ne 0) { throw 'TUN core build failed' }
} finally {
    if ($server -and (Test-Path -LiteralPath $server)) { Remove-Item -LiteralPath $server }
    $env:PERSONAL_XRAY=$previousFixture
    Pop-Location
}
