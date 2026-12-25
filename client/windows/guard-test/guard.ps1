$ErrorActionPreference = 'Stop'
if ($env:RUNNER_ENVIRONMENT -ne 'github-hosted' -or -not $IsWindows) { throw 'CI only' }
$out = Join-Path $env:RUNNER_TEMP 'win-x64'
$native = Join-Path $out 'cores/sing-box.exe'
$hash = (Get-FileHash -LiteralPath $native -Algorithm SHA256).Hash
dotnet publish "$PSScriptRoot/../app/PersonalVpn.csproj" -o $out --no-self-contained -r win-x64 -p:PeregrineLab=true -p:SingBoxHash=$hash
if ($LASTEXITCODE) { throw 'Service fixture build failed' }
dotnet publish "$PSScriptRoot/guard-test.csproj" -o $out --no-self-contained -r win-x64 -p:PeregrineLab=true -p:SingBoxHash=$hash
if ($LASTEXITCODE) { throw 'Guard fixture build failed' }
$vs = & "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (-not $vs) { throw 'Missing hosted MSVC toolchain' }
& "$vs\Common7\Tools\Launch-VsDevShell.ps1" -SkipAutomaticLocation -Arch amd64 -HostArch amd64
& cl.exe /nologo /O2 /std:c11 /TC "$PSScriptRoot\first_socket.c" "/Fo$out\first_socket.obj" "/Fe$out\first_socket.exe" /link ws2_32.lib
if ($LASTEXITCODE) { throw 'Native first-socket fixture build failed' }
$zone = '.pvn-' + [Guid]::NewGuid().ToString('N') + '.test'
$rule = Add-DnsClientNrptRule -Namespace $zone -NameServers '127.0.0.53' -PassThru
$labAddress = $null
$service = $null
$complete = $false
$safe = $null
try {
    $safe = Add-DnsClientNrptRule -Namespace ('.via' + $zone) -NameServers '172.28.255.2' -PassThru
    $path = Join-Path $out 'PersonalVPN.exe'
    if (Get-Service -Name PersonalVpnService -ErrorAction SilentlyContinue) { throw 'Expected a fresh hosted VM' }
    $install = Start-Process -FilePath $path -ArgumentList '--install-adapter','--report','install.json' -WorkingDirectory $out -WindowStyle Hidden -PassThru -Wait
    if (Test-Path "$out/install.json") { Get-Content "$out/install.json" }
    if ($install.ExitCode -ne 0) { throw 'Service installation failed' }
    $service = Get-Service -Name PersonalVpnService
    $runtime = Get-CimInstance Win32_Service -Filter "Name='PersonalVpnService'"
    if ($runtime.StartName -ne 'LocalSystem') { throw 'Service identity' }
    Write-Host "LocalSystem service PID=$($runtime.ProcessId)"
    if (-not (Get-NetIPAddress -AddressFamily IPv6 | Where-Object { $_.IPAddress -like '2001:db8:*' })) {
        $loop = (Get-NetIPAddress -IPAddress '::1').InterfaceIndex
        $labAddress = New-NetIPAddress -IPAddress '2001:db8::65' -PrefixLength 64 -InterfaceIndex $loop -PolicyStore ActiveStore
    }
    Start-Sleep -Seconds 2
    Get-NetAdapter -Name PersonalVPN -IncludeHidden -ErrorAction Continue | Format-Table Name,Status,InterfaceGuid
    $resolver = Get-CimInstance Win32_Service -Filter "Name='Dnscache'"
    if ($resolver.State -ne 'Running' -or !$resolver.ProcessId) { throw 'DNS client service required' }
    Write-Host "Dnscache PID=$($resolver.ProcessId)"
    $registry = Get-Content "$PSScriptRoot/../../../spec/runtime_registry.json" -Raw | ConvertFrom-Json
    $nic = Get-NetRoute -AddressFamily IPv4 -DestinationPrefix '0.0.0.0/0' | Sort-Object RouteMetric | Select-Object -First 1
    $env:PVN_NIC_INDEX = $nic.InterfaceIndex
    $env:PVN_OLD_FORWARD = [int](Get-NetIPInterface -InterfaceIndex $nic.InterfaceIndex -AddressFamily IPv4).Forwarding
    try {
        python -u "$PSScriptRoot/guard.py" $zone $out $resolver.ProcessId $runtime.ProcessId $registry.policy_direct_recovery_ms $registry.cancel_limit_ms
        if ($LASTEXITCODE) { throw 'Hosted DNS / WFP preflight failed' }
    } finally {
        & "$out/guard-test.exe" lease $env:PVN_OLD_FORWARD $env:PVN_NIC_INDEX
        if ($LASTEXITCODE) { throw 'Failed to restore runner NIC' }
    }
    & "$out/guard-test.exe" recovery-live
    if ($LASTEXITCODE) { throw 'P3 live recovery and NLM-to-WPF failed' }
    if ($env:PVN_TEST_UPLINK -eq 'true') {
        $env:PERSONAL_XRAY = Join-Path $env:RUNNER_TEMP 'uplink-xray.exe'
        $env:PVN_GUARD = Join-Path $out 'guard-test.exe'
        $env:PVN_UPLINK = (Get-NetIPAddress -InterfaceIndex $nic.InterfaceIndex -AddressFamily IPv4 -AddressState Preferred | Where-Object { -not $_.SkipAsSource } | Select-Object -First 1).IPAddress
        if (-not $env:PVN_UPLINK) { throw 'Missing physical IPv4 fixture' }
        # Dotted native arguments must be quoted. PowerShell can otherwise
        # split -test.run into the unknown flag -test and a separate .run.
        $uplinkLog = & "$env:RUNNER_TEMP/uplink.test.exe" '-test.v' '-test.run=^TestServiceUplink$' '-test.timeout=4m'
        $exitCode = $LASTEXITCODE
        $uplinkLog | Write-Host
        if ($exitCode -or $uplinkLog -notcontains 'PASS') { throw 'REALITY / Hysteria 2 Wintun underlay regression' }
        foreach ($protocol in @('REALITY','Hysteria 2')) {
            if (!($uplinkLog -like "PASS ${protocol}: auto_detect_interface=true,*")) { throw "Missing authenticated payload proof for $protocol" }
        }
    }
    $complete = $true
} finally {
    try {
        if ($service) {
            Get-CimInstance Win32_Service -Filter "Name='PersonalVpnService'" | Format-Table State, ExitCode, ProcessId, AcceptStop
            # Exercise the same QueryServiceStatusEx / ControlService path as
            # upgrades. Assert the final Win32 status and check idempotence.
            foreach ($pass in 1,2) {
                & "$out/guard-test.exe" scm-stop
                if ($LASTEXITCODE -ne 0) { throw "SCM stop check failed on pass $pass" }
                $end = Get-CimInstance Win32_Service -Filter "Name='PersonalVpnService'"
                $end | Format-Table State, ExitCode, ProcessId, AcceptStop
                if ($end.State -ne 'Stopped' -or $end.ExitCode -ne 0 -or $end.ProcessId -ne 0) {
                    throw 'Service failed to reach a clean stop'
                }
            }
            if ($complete) {
                & "$PSScriptRoot/owner.ps1" -OutDir $out
                python "$PSScriptRoot/verify_scm.py" "$out/scm-trace.txt"
                if ($LASTEXITCODE) { throw 'Service lifecycle validation failed' }
                $service.Dispose()
                $removed = Start-Process -FilePath $path -ArgumentList '--uninstall-adapter' -WindowStyle Hidden -PassThru -Wait
                if ($removed.ExitCode -ne 0) { throw 'Service uninstallation failed' }
                if (Get-CimInstance Win32_Service -Filter "Name='PersonalVpnService'") { throw 'Service registration remains' }
                $inventory = & "$out/guard-test.exe" inventory
                if ($LASTEXITCODE -ne 0 -or $inventory -ne '0') { throw 'Runtime locks remained after uninstall' }
                Write-Host "Verified uninstall, service registration absent and no owned WFP objects"
            } else {
                # Best-effort disposal follows a failed test on this disposable VM only.
                Remove-Service -Name PersonalVpnService
            }
        }
    } finally {
        if (Test-Path "$out/scm-trace.txt") { Get-Content "$out/scm-trace.txt" }
        if (Test-Path "$out/lab-errors.txt") {
            Get-Content "$out/lab-errors.txt" | Select-String 'capture sources|process path|search process|198\.18\.0\.2:|generation=|ERROR|failed'
        }
        if ($safe) { Remove-DnsClientNrptRule -Name $safe.Name -Force }
        if ($labAddress) { Remove-NetIPAddress -IPAddress '2001:db8::65' -InterfaceIndex $loop -PolicyStore ActiveStore -Confirm:$false }
        Remove-DnsClientNrptRule -Name $rule.Name -Force
        if (Get-DnsClientNrptRule | Where-Object { $_.Name -in @($rule.Name,$safe.Name) }) { throw 'Lab policy cleanup failed' }
    }
}
