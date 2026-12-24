param([Parameter(Mandatory=$true)][ValidateSet('x64','x86')][string]$Architecture)
$ErrorActionPreference='Stop'
if ($env:RUNNER_ENVIRONMENT -ne 'github-hosted' -or -not $IsWindows) { throw 'Requires hosted Windows CI' }
$version=(Get-Content client/VERSION -Raw).Trim()
$source=Join-Path $env:RUNNER_TEMP "win-$Architecture"
# The x64 folder also holds the instrumented SCM lab. Copy only qualified inputs.
$target=(New-Item -ItemType Directory -Path dist/windows -Force).FullName
foreach ($file in @('CLIENT-VERSION.txt',"architecture-$Architecture.txt",'install.ps1','README.md','reset-tun.ps1','THIRD-PARTY.txt')) {
    Copy-Item -LiteralPath (Join-Path $source $file) -Destination $target
}
$icons=New-Item -ItemType Directory -Path "$target/Assets"
Copy-Item -LiteralPath "$source/Assets/personal-vpn.ico" -Destination $icons.FullName
$cores=New-Item -ItemType Directory -Path "$target/cores"
foreach ($file in @('sing-box.exe','wintun.dll','LICENSE-sing-box.txt','LICENSE-Wintun.txt')) {
    Copy-Item -LiteralPath "$source/cores/$file" -Destination $cores.FullName
}
$hash=(Get-FileHash "$target/cores/sing-box.exe").Hash
dotnet publish client/windows/app/PersonalVpn.csproj -c Release -r "win-$Architecture" --self-contained true -o $target --disable-build-servers -p:DebugType=None -p:DebugSymbols=false -p:PeregrineLab=false "-p:SingBoxHash=$hash"
if ($LASTEXITCODE) { throw 'Managed publish failed' }
if ([Diagnostics.FileVersionInfo]::GetVersionInfo("$target/PersonalVPN.exe").ProductVersion.Split('+')[0] -ne $version) { throw 'Wrong version' }
if ([Text.Encoding]::Unicode.GetString([IO.File]::ReadAllBytes("$target/PersonalVPN.dll")).Contains("Recovery-Faults")) { throw 'Lab symbol in release' }
$compiler=Get-ChildItem 'C:/Program Files (x86)/Inno Setup*/ISCC.exe' | Select-Object -First 1
if (!$compiler) { throw 'Inno Setup missing' }
& $compiler.FullName '/Qp' "/DArchitecture=$Architecture" "/DAppVersion=$version" "/DPackageDir=$target" client/windows/setup.iss
if ($LASTEXITCODE) { throw 'Inno build failed' }
function Get-ProxySnapshot {
    Get-ItemProperty -LiteralPath 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings' | Select-Object ProxyEnable,ProxyServer,ProxyOverride,AutoConfigURL | ConvertTo-Json -Compress
}
$before=Get-ProxySnapshot
./client/windows/tools/test-upgrade.ps1 -Architecture $Architecture -Version $version
if ($LASTEXITCODE) { throw 'Upgrade integration failed' }
$uninstaller=Get-ChildItem "$env:ProgramFiles/PersonalVPN/unins*.exe"
if ($uninstaller.Count -ne 1) { throw 'Expected one registered uninstaller' }
$result=Start-Process -FilePath $uninstaller.FullName -ArgumentList @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART') -Wait -PassThru -WindowStyle Hidden
if ($result.ExitCode -ne 0) { throw 'Uninstall failed' }
if (Get-Service -Name PersonalVpnService,PersonalVPNAdapter -ErrorAction SilentlyContinue) { throw 'Service left after uninstall' }
if (Get-NetRoute -ErrorAction Stop | Where-Object InterfaceAlias -eq 'PersonalVPN') { throw 'Route left after uninstall' }
if ((Get-ProxySnapshot) -ne $before) { throw 'Proxy changed during installation' }
$stage=(New-Item -ItemType Directory -Path "stage-$Architecture").FullName
Copy-Item -LiteralPath "dist/PersonalVPN-Setup-$version-$Architecture.exe" -Destination $stage
Compress-Archive -Path "$target/*" -DestinationPath "$stage/PersonalVPN-windows-$Architecture-$version.zip" -CompressionLevel Optimal
$lines=foreach($file in Get-ChildItem $stage -File) { (Get-FileHash $file.FullName).Hash.ToLowerInvariant()+'  '+$file.Name }
$lines | Set-Content "$stage/SHA256SUMS-$Architecture.txt" -Encoding ascii
Write-Output "P4-14 verified upgrade, reinstall and uninstall on $Architecture"
