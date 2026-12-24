$ErrorActionPreference = 'Stop'
if ($env:RUNNER_ENVIRONMENT -ne 'github-hosted' -or -not $IsWindows) { throw 'CI only' }
$out = Join-Path $env:RUNNER_TEMP 'win-x64'
$native = Join-Path $out 'cores/sing-box.exe'
$hash = (Get-FileHash -LiteralPath $native -Algorithm SHA256).Hash
dotnet publish "$PSScriptRoot/../app/PersonalVpn.csproj" -o $out --no-self-contained -r win-x64 -p:PeregrineLab=true -p:SingBoxHash=$hash
if ($LASTEXITCODE) { throw 'Service fixture build failed' }
dotnet publish "$PSScriptRoot/guard-test.csproj" -o $out --no-self-contained -r win-x64 -p:PeregrineLab=true -p:SingBoxHash=$hash
if ($LASTEXITCODE) { throw 'Guard fixture build failed' }
$zone = '.pvn-' + [Guid]::NewGuid().ToString('N') + '.test'
$rule = Add-DnsClientNrptRule -Namespace $zone -NameServers '127.0.0.53' -PassThru
$labAddress = $null
$service = $null
$safe = $null
try {
    $safe = Add-DnsClientNrptRule -Namespace ('.via' + $zone) -NameServers '172.28.255.2' -PassThru
    $path = Join-Path $out 'PersonalVPN.exe'
    $service = New-Service -Name 'PersonalVpnService' -BinaryPathName ('"'+$path+'" --adapter-service') -StartupType Manual
    $parameters = 'HKLM:\SYSTEM\CurrentControlSet\Services\PersonalVpnService\Parameters'
    New-Item -Path $parameters -Force | Out-Null
    New-ItemProperty -Path $parameters -Name OwnerSid -Value ([Security.Principal.WindowsIdentity]::GetCurrent().User.Value) -PropertyType String | Out-Null
    Start-Service -Name $service.Name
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
    python -u "$PSScriptRoot/guard.py" $zone $out $resolver.ProcessId $runtime.ProcessId $registry.policy_direct_recovery_ms
    if ($LASTEXITCODE) { throw 'Hosted DNS / WFP preflight failed' }
} finally {
    if ($service) {
        Get-CimInstance Win32_Service -Filter "Name='PersonalVpnService'" | Format-Table State, ExitCode, ProcessId, AcceptStop
        Stop-Service -Name $service.Name -ErrorAction Continue
        Remove-Service -Name $service.Name -ErrorAction Continue
    }
    if (Test-Path "$out/lab-errors.txt") { Get-Content "$out/lab-errors.txt" -Tail 12 }
    if ($safe) { Remove-DnsClientNrptRule -Name $safe.Name -Force }
    if ($labAddress) { Remove-NetIPAddress -IPAddress '2001:db8::65' -InterfaceIndex $loop -PolicyStore ActiveStore -Confirm:$false }
    Remove-DnsClientNrptRule -Name $rule.Name -Force
    if (Get-DnsClientNrptRule | Where-Object Name -eq $rule.Name) { throw 'Lab policy cleanup failed' }
}
