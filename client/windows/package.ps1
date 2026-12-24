param([ValidateSet('x64','x86')][string]$Architecture = 'x64', [string]$Output = (Join-Path $PSScriptRoot '../../dist/windows'))
$ErrorActionPreference = 'Stop'
$packageRoot = [IO.Path]::GetFullPath($Output)
$cores = Join-Path $packageRoot 'cores'
$temporary = Join-Path $env:RUNNER_TEMP ('personal-vpn-core-downloads-' + $Architecture)
New-Item -ItemType Directory -Force -Path $cores,$temporary | Out-Null
Copy-Item -LiteralPath (Join-Path $PSScriptRoot '../VERSION') -Destination (Join-Path $packageRoot 'CLIENT-VERSION.txt')
function Expand-Verified([string]$Url,[string]$Hash,[string]$Name) {
    $archive = Join-Path $temporary ($Name + '.zip')
    Invoke-WebRequest $Url -OutFile $archive
    if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $Hash) { throw "$Name archive checksum mismatch" }
    $folder = Join-Path $temporary $Name
    Expand-Archive -LiteralPath $archive -DestinationPath $folder -Force
    return $folder
}
$is32 = $Architecture -eq 'x86'
Set-Content -LiteralPath (Join-Path $packageRoot ('architecture-' + $Architecture + '.txt')) -Value $Architecture -Encoding ascii
# Reuse binaries already built and qualified by Actions for an identical recipe.
$recipe = (Get-FileHash (Join-Path $PSScriptRoot 'build-tun-core.ps1')).Hash
$sourceRecipe = $recipe + ':' + $Architecture + ':' + (Get-FileHash (Join-Path $PSScriptRoot 'package.ps1')).Hash + ':' + ((Get-ChildItem (Join-Path $PSScriptRoot 'native') -File | Sort-Object Name | ForEach-Object { $_.Name + ':' + (Get-FileHash $_.FullName).Hash }) -join ':')
$sourceRecipe += ':' + ((Get-ChildItem -Path "$PSScriptRoot/../../core/singbox/*","$PSScriptRoot/../../spec/generated/go/*" -File | Sort-Object Name | ForEach-Object { (Get-FileHash $_.FullName).Hash }) -join ':')
$cacheMetadata = Join-Path $cores 'native-candidate.json'
$candidate = if ($env:GITHUB_ACTIONS -eq 'true' -and (Test-Path $cacheMetadata)) { Get-Content $cacheMetadata -Raw | ConvertFrom-Json } else { $null }
$nativeNames = @('sing-box.exe','wintun.dll')
$cached = $null -ne $candidate -and $candidate.recipe -eq $sourceRecipe
if ($cached) {
    foreach ($name in $nativeNames) {
        if (-not (Test-Path (Join-Path $cores $name)) -or (Get-FileHash (Join-Path $cores $name)).Hash -ne $candidate.hashes.$name) { throw 'Native build candidate checksum mismatch' }
    }
    Write-Output 'Reusing source-matched native candidate. Managed / native integration and installer gates still run.'
} else {
& (Join-Path $PSScriptRoot 'build-tun-core.ps1') -Architecture $Architecture -Destination (Join-Path $cores 'sing-box.exe')
Invoke-WebRequest 'https://raw.githubusercontent.com/SagerNet/sing-box/c005f35300ce76427dc285481ec5695f5b179cd2/LICENSE' -OutFile (Join-Path $cores 'LICENSE-sing-box.txt')
$wintun = Expand-Verified 'https://www.wintun.net/builds/wintun-0.14.1.zip' '07C256185D6EE3652E09FA55C0B673E2624B565E02C4B9091C79CA7D2F24EF51' 'wintun'
$winArch = if ($is32) { 'x86' } else { 'amd64' }
$driver = Join-Path $wintun "wintun/bin/$winArch/wintun.dll"
if ((Get-AuthenticodeSignature -LiteralPath $driver).Status -ne 'Valid') { throw 'Wintun signature verification failed' }
Copy-Item -LiteralPath $driver -Destination $cores
Copy-Item -LiteralPath (Join-Path $wintun 'wintun/LICENSE.txt') -Destination (Join-Path $cores 'LICENSE-Wintun.txt')
}
if ((Get-AuthenticodeSignature -LiteralPath (Join-Path $cores 'wintun.dll')).Status -ne 'Valid') { throw 'Packaged Wintun signature verification failed' }
$candidateHashes = @{}; foreach ($name in $nativeNames) { $candidateHashes[$name] = (Get-FileHash (Join-Path $cores $name)).Hash }
@{ recipe=$sourceRecipe; hashes=$candidateHashes } | ConvertTo-Json -Depth 3 | Set-Content $cacheMetadata -Encoding utf8
foreach ($file in @('install.ps1','README.md','reset-tun.ps1')) { Copy-Item -LiteralPath (Join-Path $PSScriptRoot $file) -Destination $packageRoot }
New-Item -ItemType Directory -Force -Path (Join-Path $packageRoot 'Assets') | Out-Null
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'app/Assets/personal-vpn.ico') -Destination (Join-Path $packageRoot 'Assets/personal-vpn.ico')
@'
Native components: verified downloads and a pinned source build with embedded runtime hash:
sing-box v1.14.4 + Personal VPN persistent-adapter / destination-egress patches (build-tun-core.ps1 and native/), GPL-3.0: https://github.com/SagerNet/sing-box/tree/v1.14.4
Wintun 0.14.1, signed redistributable license: https://www.wintun.net/
.NET runtime / WPF: https://github.com/dotnet/runtime and https://github.com/dotnet/wpf
Application source: https://github.com/kittawat-thongpud/personal-vpn-server/tree/main/client/windows/app
'@ | Set-Content -LiteralPath (Join-Path $packageRoot 'THIRD-PARTY.txt') -Encoding utf8
