param([ValidateSet('x86','x64')][string]$Architecture, [string]$Version)
$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:RUNNER_ENVIRONMENT -ne 'github-hosted') { throw 'Upgrade integration tests require an isolated GitHub-hosted runner.' }
$root = Join-Path $env:ProgramFiles 'PersonalVPN'
$oldRoot = Join-Path $(if ($Architecture -eq 'x86') { ${env:ProgramFiles(x86)} } else { $env:ProgramFiles }) ('PersonalVPN/0.7.2-' + $Architecture)
$setup = (Resolve-Path "dist/PersonalVPN-Setup-$Version-$Architecture.exe").Path
$asset = "PersonalVPN-Setup-0.7.2-$Architecture.exe"
gh release download client-v0.7.2 --repo $env:GITHUB_REPOSITORY --pattern $asset --dir $env:RUNNER_TEMP
if ($LASTEXITCODE -ne 0) { throw 'Previous installer download failed' }
$oldSetup = Join-Path $env:RUNNER_TEMP $asset
$expected = if ($Architecture -eq 'x86') { '217c71a27c8ac0796eb63c137d2255f0e753861024cd5f3dc7b568088ac4680c' } else { '96e4a97cdbed9f514f28c4d820f54a50a6818837bf6cb051e2664e2d71023dc4' }
if ((Get-FileHash $oldSetup).Hash -ne $expected) { throw 'Previous installer hash mismatch' }
$stableSetup = $null
$upgrade105 = $Version -eq '1.0.6' -or $Version -match '^1\.0\.5(-rc\.[1-9])?$'
$baseline = switch ($Version) {
    { $upgrade105 -or $_ -match '^1\.0\.[01234](-dev\.\d+)?$' } { @{ Version='0.9.8'; x86='14cd8b672985f9c9b49cedbcbde39e61a6a116124f87bf400144aac7e52dcd61'; x64='343dc5271d92e694c181e72f55cf033b619c7f368af144f25d2da6f55187ea1b' } }
    '0.9.7' { @{ Version='0.9.6'; x86='5b1eebd460933bb25bc47623e246375b46ceca130fecefaa0ce705f4e6ea4818'; x64='9919b272005e65b77993f4f476b2158f2ed5e7a7b8e6f35b5fadf95dbc890592' } }
    '0.9.8' { @{ Version='0.9.7'; x86='924732c1ae874a076b64b7bd010612ab7133bf63596009f8e4538bc4f7e625f3'; x64='20d38df2b0e550697dd5506dc6803bcab4262f922dd0bfcb9e331bd68b988f8e' } }
}
if ($baseline) {
    $stableVersion = $baseline.Version
    $stableAsset = "PersonalVPN-Setup-$stableVersion-$Architecture.exe"
    gh release download "client-v$stableVersion" --repo $env:GITHUB_REPOSITORY --pattern $stableAsset --dir $env:RUNNER_TEMP
    if ($LASTEXITCODE -ne 0) { throw "Stable $stableVersion installer download failed" }
    $stableSetup = Join-Path $env:RUNNER_TEMP $stableAsset
    if ((Get-FileHash $stableSetup).Hash -ne $baseline[$Architecture]) { throw "Stable $stableVersion installer hash mismatch" }
}
function Install([string]$Installer, [string]$Name, [string]$Directory='') {
    $arguments = @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/SP-','/LOGCLOSEAPPLICATIONS',('/LOG="'+(Join-Path $env:RUNNER_TEMP ($Name+'.log'))+'"'))
    if ($Directory) { $arguments += '/DIR="'+$Directory+'"' }
    $process = Start-Process -FilePath $Installer -ArgumentList $arguments -PassThru -WindowStyle Hidden
    if (-not $process.WaitForExit(240000)) { $process.Kill(); throw "$Name installer timed out" }
    if ($process.ExitCode -ne 0) { Select-String -LiteralPath (Join-Path $env:RUNNER_TEMP ($Name+'.log')) -Pattern 'preparation|RestartManager found|failed|error|result code' | ForEach-Object Line; Get-Content (Join-Path $env:RUNNER_TEMP ($Name+'.log')) -Tail 35; throw "$Name installer exit: $($process.ExitCode)" }
    Select-String -LiteralPath (Join-Path $env:RUNNER_TEMP ($Name+'.log')) -Pattern 'Previous user shortcut:|Mapped Program Files shortcut' | ForEach-Object { Write-Output $_.Line }
}
function LaunchIdle([string]$Exe) {
    $process = Start-Process -FilePath $Exe -PassThru -WindowStyle Hidden
    $ready = $false
    for ($i=0; $i -lt 150; $i++) {
        if ($process.HasExited) { throw 'Idle GUI exited before upgrade' }
        try { $signal = [Threading.EventWaitHandle]::OpenExisting('Local\PersonalVPN-Show-'+$env:USERNAME); $signal.Dispose(); $ready=$true; break } catch [Threading.WaitHandleCannotBeOpenedException] { Start-Sleep -Milliseconds 100 }
    }
    if (-not $ready) { throw 'Idle GUI did not initialize its instance signal' }
    return $process
}
function VerifyInstalled {
    $exe = Join-Path $root 'PersonalVPN.exe'
    if ((Get-FileHash $exe).Hash -ne (Get-FileHash dist/windows/PersonalVPN.exe).Hash) { throw 'Installed app differs from qualified package' }
    if ((Get-Content (Join-Path $root 'CLIENT-VERSION.txt') -Raw).Trim() -ne $Version) { throw 'Installed shared version mismatch' }
    $driverReport = Get-Content (Join-Path $root 'driver-install.json') -Raw | ConvertFrom-Json
    if ($driverReport.result -ne 'PASS' -or $driverReport.bootstrapAttempts -notin @(1,2)) { throw 'Installed driver not ready' }
    $identity=Get-CimInstance Win32_Service -Filter "Name='PersonalVpnService'"
    if (!$driverReport.servicePid -or $driverReport.servicePid -ne $identity.ProcessId -or !$driverReport.driverVersion) {
        throw 'Setup did not verify the running adapter service and driver'
    }
    Write-Output "Adapter bootstrap PID: $($driverReport.servicePid) driver: $($driverReport.driverVersion)"
    Write-Output "Adapter bootstrap attempts: $($driverReport.bootstrapAttempts); recovery: $($driverReport.bootstrapRecovery)"
    if (Get-Service PersonalVPNAdapter -ErrorAction SilentlyContinue) { throw 'Legacy service still registered' }
    if ((Get-Service PersonalVpnService).Status -ne 'Running') { throw 'Installed adapter service is not running' }
    if ((Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Services\PersonalVpnService').ImagePath -ne ('"'+$exe+'" --adapter-service')) { throw 'Adapter service points to an old installation' }
    foreach ($obsolete in @("xray.exe","hysteria.exe")) {
        if (Test-Path -LiteralPath (Join-Path $root "cores/$obsolete")) { throw "Obsolete component $obsolete" }
    }
    $large = [IntPtr]::Zero; $small = [IntPtr]::Zero
    try {
        if ([PersonalVpnIconCheck]::ExtractIconEx((Join-Path $root 'Assets/personal-vpn.ico'),0,[ref]$large,[ref]$small,1) -ne 1 -or $large -eq [IntPtr]::Zero -or $small -eq [IntPtr]::Zero) { throw 'Windows shell cannot extract the installed desktop icon' }
    } finally { if ($large -ne [IntPtr]::Zero) { [void][PersonalVpnIconCheck]::DestroyIcon($large) }; if ($small -ne [IntPtr]::Zero) { [void][PersonalVpnIconCheck]::DestroyIcon($small) } }
    if ((Get-FileHash $settings).Hash -ne $settingsHash) { throw 'Upgrade changed encrypted user settings' }
    if (-not (Test-Path -LiteralPath (Join-Path $root "architecture-$Architecture.txt"))) { throw 'Architecture marker missing' }
    $shell = New-Object -ComObject WScript.Shell
    $commonLink = Join-Path ([Environment]::GetFolderPath('CommonDesktopDirectory')) 'Personal VPN.lnk'
    foreach ($path in @($commonLink,$userLink)) {
        $link = $shell.CreateShortcut($path)
        Write-Output "Shortcut $path -> $($link.TargetPath); working=$($link.WorkingDirectory); icon=$($link.IconLocation)"
        # Shell link APIs may preserve a directory's trailing slash or quote an
        # icon path containing spaces. Compare paths, not their display syntax.
        if ([IO.Path]::GetFullPath($link.TargetPath).TrimEnd('\') -ne $exe -or
            [IO.Path]::GetFullPath($link.WorkingDirectory).TrimEnd('\') -ne $root) { throw 'Shortcut points to an old installation' }
        if ($link.IconLocation -notmatch '^(?<path>.+),\s*(?<index>-?\d+)$' -or $Matches.index -ne '0') { throw 'Shortcut icon index is invalid' }
        $iconPath = [IO.Path]::GetFullPath($Matches.path.Trim('"'))
        if ($iconPath -ne (Join-Path $root 'Assets/personal-vpn.ico')) { throw 'Shortcut icon is not a stable standalone ICO' }
        if (-not (Test-Path -LiteralPath $iconPath)) { throw 'Shortcut icon missing' }
    }
    if (Test-Path -LiteralPath $legacyUserLink) { throw 'The owned legacy PersonalVPN.lnk was not consolidated' }
    $key = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\{5A4D9679-160C-4DAA-A3E8-06409432D512}_is1'
    if ($key.DisplayVersion -ne $Version -or $key.InstallLocation.TrimEnd('\') -ne $root) { throw 'Stable uninstall registration mismatch' }
    foreach ($view in @([Microsoft.Win32.RegistryView]::Registry32,[Microsoft.Win32.RegistryView]::Registry64)) {
        $hive = [Microsoft.Win32.RegistryKey]::OpenBaseKey([Microsoft.Win32.RegistryHive]::LocalMachine,$view)
        try { foreach ($arch in @('x86','x64')) { $legacy=$hive.OpenSubKey('SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\{5A4D9679-160C-4DAA-A3E8-06409432D512}-'+$arch+'_is1'); if ($legacy) { $legacy.Dispose(); throw 'Legacy uninstall entry remains' } } } finally { $hive.Dispose() }
    }
}
Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class PersonalVpnIconCheck {
 [DllImport("shell32.dll",CharSet=CharSet.Unicode)] public static extern uint ExtractIconEx(string file,int index,out IntPtr large,out IntPtr small,uint count);
 [DllImport("user32.dll")] public static extern bool DestroyIcon(IntPtr icon);
}
'@
# A real current-user DPAPI blob is retained byte-for-byte, not merely recreated.
Add-Type -AssemblyName System.Security.Cryptography.ProtectedData
$settings = Join-Path $env:LOCALAPPDATA 'PersonalVPN/settings.dpapi'
New-Item -ItemType Directory -Force -Path (Split-Path $settings) | Out-Null
$fixture = @{
    Protocol = 'Hysteria 2'
    CaptureMode = 'Proxy'
    SelectedId = 'upgrade-fixture'
    Profiles = @(@{ Id='upgrade-fixture'; Name='Upgrade fixture'; Country='JP'; Hysteria='{"server":"203.0.113.10:443","auth":"fixture-only","tls":{"sni":"test.example"}}' })
    Sites = @{ Mode='Tunnel'; Entries=@(@{ Kind='Domain'; Value='example.org'; Action='Bypass'; Name='Saved site fixture' }) }
}
$payload = [Text.Encoding]::UTF8.GetBytes(($fixture | ConvertTo-Json -Depth 8 -Compress))
[IO.File]::WriteAllBytes($settings,[Security.Cryptography.ProtectedData]::Protect($payload,$null,[Security.Cryptography.DataProtectionScope]::CurrentUser))
Install $oldSetup 'legacy-install' $oldRoot
$note = Join-Path $oldRoot 'keep-user-note.txt'
[IO.File]::WriteAllText($note,'An unowned file must survive retiring the old package.')
$userLink = Join-Path ([Environment]::GetFolderPath('DesktopDirectory')) 'Personal VPN.lnk'
$shell = New-Object -ComObject WScript.Shell
$link = $shell.CreateShortcut($userLink); $link.TargetPath=Join-Path $oldRoot 'PersonalVPN.exe'; $link.IconLocation=$link.TargetPath+',0'; $link.Save()
$legacyUserLink = Join-Path ([Environment]::GetFolderPath('DesktopDirectory')) 'PersonalVPN.lnk'
$link = $shell.CreateShortcut($legacyUserLink); $link.TargetPath=Join-Path $oldRoot 'PersonalVPN.exe'; $link.IconLocation=$link.TargetPath+',0'; $link.Save()
$oldGui = LaunchIdle (Join-Path $oldRoot 'PersonalVPN.exe')
$settingsHash = (Get-FileHash $settings).Hash
Install $setup 'migrate-versioned-install'
if (-not $oldGui.WaitForExit(15000)) { throw 'Previous GUI is still running after migration' }
VerifyInstalled
if (Test-Path -LiteralPath (Join-Path $oldRoot 'PersonalVPN.exe')) { throw 'Old versioned application was not retired' }
if (-not (Test-Path -LiteralPath $note)) { throw 'Migration removed an unowned legacy file' }
if ($stableSetup) {
    # Establish the genuine 0.9.8 baseline before the forward migration.
    # 0.x knows only its own service and cannot remove a newer SCM registration.
    $retire = Start-Process -FilePath (Join-Path $root 'PersonalVPN.exe') -ArgumentList '--uninstall-adapter' -PassThru -WindowStyle Hidden -Wait
    if ($retire.ExitCode -ne 0 -or (Get-Service PersonalVpnService -ErrorAction SilentlyContinue)) { throw 'Candidate service still present before legacy setup' }
    Install $stableSetup 'install-stable-baseline'
    if ((Get-Service PersonalVPNAdapter).Status -ne 'Running') { throw 'Missing legacy adapter service before stable upgrade' }
    if ((Get-Content (Join-Path $root 'CLIENT-VERSION.txt') -Raw).Trim() -ne $stableVersion) { throw 'Stable baseline was not installed' }
    if ((Get-FileHash $settings).Hash -ne $settingsHash) { throw 'Stable baseline changed the saved profile or rule' }
    $stableGui = LaunchIdle (Join-Path $root 'PersonalVPN.exe')
    Install $setup 'upgrade-stable-in-place'
    if (-not $stableGui.WaitForExit(15000)) { throw 'Stable GUI remained open after upgrading' }
    VerifyInstalled
    Write-Output "Stable $stableVersion → $Version in-place upgrade retained the DPAPI profile and Site Tunnel rule"
}
if ($upgrade105 -or $Version -match '^1\.0\.[1234](-dev\.\d+)?$') {
    $file = "PersonalVPN-Setup-1.0.0-$Architecture.exe"
    $prior = Join-Path $env:RUNNER_TEMP $file
    gh release download client-v1.0.0 --repo $env:GITHUB_REPOSITORY --pattern $file --dir $env:RUNNER_TEMP
    if ($LASTEXITCODE) { throw 'Missing 1.0.0 upgrade baseline' }
    $expected = @{x64='821192200b86f73a1db3ba4b9cd71b846893c339d1f3dbc0acd766cf79f92cbb';x86='07abfae64174833c84c6104c4f84db50e33cc7c1d9fc0d931761dc2d55e767f2'}
    if ((Get-FileHash $prior).Hash -ne $expected[$Architecture]) { throw 'Incorrect 1.0.0 baseline' }
    Install $prior 'install-peregrine-baseline'
    if ((Get-Content (Join-Path $root 'CLIENT-VERSION.txt') -Raw).Trim() -ne '1.0.0') { throw 'Wrong previous version' }
    $priorGui = LaunchIdle (Join-Path $root 'PersonalVPN.exe')
    Install $setup 'upgrade-peregrine-in-place'
    if (-not $priorGui.WaitForExit(15000)) { throw 'Previous GUI remained open after upgrade' }
    VerifyInstalled
    Write-Output "Stable 1.0.0 to $Version in-place upgrade retained encrypted settings"
}
if ($upgrade105 -or $Version -match '^1\.0\.[234](-dev\.\d+)?$') {
    $file = "PersonalVPN-Setup-1.0.1-$Architecture.exe"
    $prior = Join-Path $env:RUNNER_TEMP $file
    gh release download client-v1.0.1 --repo $env:GITHUB_REPOSITORY --pattern $file --dir $env:RUNNER_TEMP
    if ($LASTEXITCODE) { throw 'Missing 1.0.1 upgrade baseline' }
    $expected = @{x64='c287fe631559026cb32b9a4c08b8206c46e0f5078bf054e75225347f91a56006';x86='49c9d224c4fd91ca10278a5c451c17feda5f1d6b55a0982b6b938c2934151bf0'}
    if ((Get-FileHash $prior).Hash -ne $expected[$Architecture]) { throw 'Incorrect 1.0.1 baseline' }
    Install $prior 'install-peregrine-101-baseline'
    if ((Get-Content (Join-Path $root 'CLIENT-VERSION.txt') -Raw).Trim() -ne '1.0.1') { throw 'Wrong previous version' }
    $priorGui = LaunchIdle (Join-Path $root 'PersonalVPN.exe')
    Install $setup 'upgrade-peregrine-101-in-place'
    if (-not $priorGui.WaitForExit(15000)) { throw 'Previous GUI remained open after upgrade' }
    VerifyInstalled
    Write-Output "Stable 1.0.1 to $Version in-place upgrade retained encrypted settings"
}
if ($upgrade105 -or $Version -match '^1\.0\.[34](-dev\.\d+)?$') {
    $file = "PersonalVPN-Setup-1.0.2-$Architecture.exe"
    $prior = Join-Path $env:RUNNER_TEMP $file
    gh release download client-v1.0.2 --repo $env:GITHUB_REPOSITORY --pattern $file --dir $env:RUNNER_TEMP
    if ($LASTEXITCODE) { throw 'Missing 1.0.2 upgrade baseline' }
    $expected = @{x64='f467dc96e72b71d874de2db54a81b984624c1b088a3f4ba48aff2ecb88a6b967';x86='554c1b37762d98c0915d9b2af502e25d63d083da387aff796196b2594ac20505'}
    if ((Get-FileHash $prior).Hash -ne $expected[$Architecture]) { throw 'Incorrect 1.0.2 baseline' }
    Install $prior 'install-peregrine-102-baseline'
    if ((Get-Content (Join-Path $root 'CLIENT-VERSION.txt') -Raw).Trim() -ne '1.0.2') { throw 'Wrong previous version' }
    $priorGui = LaunchIdle (Join-Path $root 'PersonalVPN.exe')
    Install $setup 'upgrade-peregrine-102-in-place'
    if (-not $priorGui.WaitForExit(15000)) { throw 'Previous GUI remained open after upgrade' }
    VerifyInstalled
    Write-Output "Stable 1.0.2 to $Version in-place upgrade retained encrypted settings"
}
if ($upgrade105 -or $Version -match '^1\.0\.4(-dev\.\d+)?$') {
    $file = "PersonalVPN-Setup-1.0.3-$Architecture.exe"
    $prior = Join-Path $env:RUNNER_TEMP $file
    gh release download client-v1.0.3 --repo $env:GITHUB_REPOSITORY --pattern $file --dir $env:RUNNER_TEMP
    if ($LASTEXITCODE) { throw 'Missing 1.0.3 upgrade baseline' }
    $expected = @{x64='49dbffc30d7f64df4f5c7c05c5b0e24b38276e2d5e13eaeed72fc62315788144';x86='00af43001c036bd8c35fab2f8c87a783e0acca487266f0cbeb18197ebc619a97'}
    if ((Get-FileHash $prior).Hash -ne $expected[$Architecture]) { throw 'Incorrect 1.0.3 baseline' }
    Install $prior 'install-peregrine-103-baseline'
    if ((Get-Content (Join-Path $root 'CLIENT-VERSION.txt') -Raw).Trim() -ne '1.0.3') { throw 'Wrong previous version' }
    $priorGui = LaunchIdle (Join-Path $root 'PersonalVPN.exe')
    Install $setup 'upgrade-peregrine-103-in-place'
    if (-not $priorGui.WaitForExit(15000)) { throw 'Previous GUI remained open after upgrade' }
    VerifyInstalled
    Write-Output "Stable 1.0.3 to $Version in-place upgrade retained encrypted settings"
}
if ($upgrade105) {
    $file = "PersonalVPN-Setup-1.0.4-$Architecture.exe"
    $prior = Join-Path $env:RUNNER_TEMP $file
    gh release download client-v1.0.4 --repo $env:GITHUB_REPOSITORY --pattern $file --dir $env:RUNNER_TEMP
    if ($LASTEXITCODE) { throw 'Missing 1.0.4 upgrade baseline' }
    $expected = @{x64='9514179880262ff16967fef3d3be936717ac585ac99917f6345d4bcf5abd004e';x86='082c7843cb06b40a2a3249d17ed5dbf9dff9e80ba7f3bcf273cb82585829f1cf'}
    if ((Get-FileHash $prior).Hash -ne $expected[$Architecture]) { throw 'Incorrect 1.0.4 baseline' }
    Install $prior 'install-peregrine-104-baseline'
    if ((Get-Content (Join-Path $root 'CLIENT-VERSION.txt') -Raw).Trim() -ne '1.0.4') { throw 'Wrong previous version' }
    $priorGui = LaunchIdle (Join-Path $root 'PersonalVPN.exe')
    Install $setup 'upgrade-peregrine-104-in-place'
    if (-not $priorGui.WaitForExit(15000)) { throw 'Previous GUI remained open after upgrade' }
    VerifyInstalled
    Write-Output "Stable 1.0.4 to $Version in-place upgrade retained encrypted settings"
}
if ($Version -eq '1.0.5') {
    $file = "PersonalVPN-Setup-1.0.5-rc.1-$Architecture.exe"
    $prior = Join-Path $env:RUNNER_TEMP $file
    gh release download client-v1.0.5-rc.1 --repo $env:GITHUB_REPOSITORY --pattern $file --dir $env:RUNNER_TEMP
    if ($LASTEXITCODE) { throw 'Missing 1.0.5-rc.1 upgrade baseline' }
    $expected = @{x64='bbbb8cd378442d616595f007e52f07ed19d953d31b5d81a6d7e43ea1882bcad9';x86='48607f56ca3a2a781ceb6730d6c396071c1fc4555712b7d3a6251f35fff50c90'}
    if ((Get-FileHash $prior).Hash -ne $expected[$Architecture]) { throw 'Incorrect 1.0.5-rc.1 baseline' }
    Install $prior 'install-peregrine-105-rc1-baseline'
    if ((Get-Content (Join-Path $root 'CLIENT-VERSION.txt') -Raw).Trim() -ne '1.0.5-rc.1') { throw 'Wrong previous version' }
    $priorGui = LaunchIdle (Join-Path $root 'PersonalVPN.exe')
    Install $setup 'upgrade-peregrine-105-rc1-in-place'
    if (-not $priorGui.WaitForExit(15000)) { throw 'Previous GUI remained open after upgrade' }
    VerifyInstalled
    Write-Output "RC 1.0.5-rc.1 to $Version in-place upgrade retained encrypted settings"
}
if ($Version -eq '1.0.6') {
    $file = "PersonalVPN-Setup-1.0.5-$Architecture.exe"
    $prior = Join-Path $env:RUNNER_TEMP $file
    gh release download client-v1.0.5 --repo $env:GITHUB_REPOSITORY --pattern $file --dir $env:RUNNER_TEMP
    if ($LASTEXITCODE) { throw 'Missing 1.0.5 upgrade baseline' }
    $expected = @{x64='684f2579cbe649b0bbd1f0bbd65b8241d00764e3f7def8d420eab2836c393ac3';x86='bc180e4bfb3cbc0c059e332609d96110c5f3c569b4c0729ee34785ef9819a6ef'}
    if ((Get-FileHash $prior).Hash -ne $expected[$Architecture]) { throw 'Incorrect 1.0.5 baseline' }
    Install $prior 'install-peregrine-105-baseline'
    if ((Get-Content (Join-Path $root 'CLIENT-VERSION.txt') -Raw).Trim() -ne '1.0.5') { throw 'Wrong previous version' }
    $priorGui = LaunchIdle (Join-Path $root 'PersonalVPN.exe')
    Install $setup 'upgrade-peregrine-105-in-place'
    if (-not $priorGui.WaitForExit(15000)) { throw 'Previous GUI remained open after upgrade' }
    VerifyInstalled
    Write-Output "Stable 1.0.5 to $Version in-place upgrade retained encrypted settings"
}
# Same-version reinstall updates the same product/directory while a GUI is open.
$current = LaunchIdle (Join-Path $root 'PersonalVPN.exe')
$settingsHash = (Get-FileHash $settings).Hash
Install $setup 'reinstall-in-place'
if (-not $current.WaitForExit(15000)) { throw 'Previous GUI remained mapped across in-place update' }
VerifyInstalled
$report = [ordered]@{result='PASS';architecture=$Architecture;version=$Version;installed=$root;checks=@('versioned migration and old GUI closure','single stable directory and uninstall identity','same-version reinstall closes idle GUI','encrypted settings preserved','common and shadowing user shortcut repaired','legacy PersonalVPN.lnk consolidated','standalone icon exists','owned old files retired; unowned file retained','persistent adapter service ready')}
if ($stableSetup) { $report['stableBaseline'] = $stableVersion; $report.checks += "previous stable $stableVersion in-place upgrade retained encrypted settings and Site Tunnel rule" }
$report | ConvertTo-Json -Depth 6 | Tee-Object -FilePath (Join-Path $env:RUNNER_TEMP 'upgrade.json')
