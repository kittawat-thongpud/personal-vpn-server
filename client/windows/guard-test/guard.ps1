$ErrorActionPreference = 'Stop'
if ($env:RUNNER_ENVIRONMENT -ne 'github-hosted' -or -not $IsWindows) { throw 'CI only' }
$out = Join-Path $env:RUNNER_TEMP 'p2-guard'
dotnet publish "$PSScriptRoot/guard-test.csproj" -o $out --no-self-contained -r win-x64
if ($LASTEXITCODE) { throw 'Guard fixture build failed' }
$zone = '.pvn-' + [Guid]::NewGuid().ToString('N') + '.test'
$rule = Add-DnsClientNrptRule -Namespace $zone -NameServers '127.0.0.53' -PassThru
$labAddress = $null
try {
    if (-not (Get-NetIPAddress -AddressFamily IPv6 | Where-Object { $_.IPAddress -like '2001:db8:*' })) {
        $loop = (Get-NetIPAddress -IPAddress '::1').InterfaceIndex
        $labAddress = New-NetIPAddress -IPAddress '2001:db8::65' -PrefixLength 64 -InterfaceIndex $loop -PolicyStore ActiveStore
    }
    Start-Sleep -Seconds 2
    $resolver = Get-CimInstance Win32_Service -Filter "Name='Dnscache'"
    if ($resolver.State -ne 'Running' -or !$resolver.ProcessId) { throw 'DNS client service required' }
    Write-Host "Dnscache PID=$($resolver.ProcessId)"
    python -u "$PSScriptRoot/guard.py" $zone $out $resolver.ProcessId
    if ($LASTEXITCODE) { throw 'Hosted DNS / WFP preflight failed' }
} finally {
    if ($labAddress) { Remove-NetIPAddress -IPAddress '2001:db8::65' -InterfaceIndex $loop -PolicyStore ActiveStore -Confirm:$false }
    Remove-DnsClientNrptRule -Name $rule.Name -Force
    if (Get-DnsClientNrptRule | Where-Object Name -eq $rule.Name) { throw 'Lab policy cleanup failed' }
}
