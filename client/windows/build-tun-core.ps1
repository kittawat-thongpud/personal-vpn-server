param([ValidateSet('x64','x86')][string]$Architecture, [string]$Destination)
$ErrorActionPreference = 'Stop'
$patchRoot = Join-Path $PSScriptRoot 'native'
$shared = (Resolve-Path "$PSScriptRoot/../../core/singbox").Path
$spec = (Resolve-Path "$PSScriptRoot/../../spec").Path
$commit = (Get-Content "$spec/contracts.json" -Raw | ConvertFrom-Json).sing_box_revision
$source = Join-Path $env:RUNNER_TEMP ('personal-vpn-sing-box-' + $Architecture)
git -c core.autocrlf=false clone --config core.autocrlf=false --filter=blob:none https://github.com/SagerNet/sing-box.git $source
if ($LASTEXITCODE -ne 0) { throw 'Source clone failed' }
Push-Location $source
try {
    git checkout --detach $commit
    if ($LASTEXITCODE -ne 0 -or (git rev-parse HEAD) -ne $commit) { throw 'Source revision mismatch' }
    python "$shared/check_patch.py"
    if ($LASTEXITCODE -ne 0) { throw 'Pinned TLS anchors failed' }
    New-Item -ItemType Directory -Force -Path experimental/peregrinespec,experimental/personalvpn,cmd/peregrine | Out-Null
    Copy-Item "$spec/generated/go/spec.go" experimental/peregrinespec/
    Copy-Item "$shared/personal*.go" experimental/libbox/
    Copy-Item "$shared/health_test.go" experimental/libbox/personal_health_test.go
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
    go test -mod=vendor -tags $tags -ldflags '-checklinkname=0' ./experimental/personalvpn ./experimental/libbox -run 'Test(PersonalTrace|PersonalHealthHysteria|ProbeCancellation|ConcurrentClose|CloseDeadline)' -count=1 -v
    if ($LASTEXITCODE -ne 0) { throw "Native wrapper qualification failed ($Architecture)" }
    go test -mod=vendor -tags $tags ./vendor/github.com/sagernet/sing-tun -run TestPersonalVPN -count=1 -v
    if ($LASTEXITCODE -ne 0) { throw 'Windows native egress regression tests failed' }
    go build -mod=vendor -trimpath -tags $tags -ldflags '-checklinkname=0 -s -w -X github.com/sagernet/sing-box/constant.Version=1.14.4-peregrine' -o $Destination ./cmd/peregrine
    if ($LASTEXITCODE -ne 0) { throw 'TUN core build failed' }
} finally { Pop-Location }
