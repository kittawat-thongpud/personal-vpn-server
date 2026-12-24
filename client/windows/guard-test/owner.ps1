# Only called in the hosted runner after the hard-kill suite and both stop checks.
param([string]$OutDir)
$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:RUNNER_ENVIRONMENT -ne 'github-hosted') { throw 'Requires a disposable hosted VM' }
$registry = 'HKLM:\SYSTEM\CurrentControlSet\Services\PersonalVpnService\Parameters'
$initial = Get-ItemPropertyValue -Path $registry -Name OwnerSid
$testName = 'Pvn' + [Guid]::NewGuid().ToString('N').Substring(0,12)
$secret = ConvertTo-SecureString ([Guid]::NewGuid().ToString('N') + 'zZ!1') -AsPlainText -Force
$user = New-LocalUser -Name $testName -Password $secret
try {
    Add-LocalGroupMember -SID 'S-1-5-32-545' -Member $user
    $creds = [pscredential]::new("$env:COMPUTERNAME\$testName",$secret)
    # The new user receives a read-only client copy and no access to the
    # service executable directory or runner workspace beyond existing ACLs.
    $app = Join-Path $env:ProgramFiles $testName
    New-Item -ItemType Directory -Path $app | Out-Null
    foreach ($file in Get-ChildItem -LiteralPath $OutDir -File) {
        if ($file.Extension -in '.exe','.dll' -or $file.Name -match '\.(deps|runtimeconfig)\.json$') {
            Copy-Item -LiteralPath $file.FullName -Destination $app
        }
    }
    Set-ItemProperty -Path $registry -Name OwnerSid -Value $user.SID.Value
    Start-Service -Name PersonalVpnService
    $proof = Join-Path $env:RUNNER_TEMP 'pvn-owner.txt'
    $diagnostics = Join-Path $env:RUNNER_TEMP 'pvn-owner-errors.txt'
    $proc = Start-Process -FilePath "$app\guard-test.exe" -ArgumentList 'standard-owner' -WindowStyle Hidden -Credential $creds -LoadUserProfile -WorkingDirectory $app -PassThru -RedirectStandardOutput $proof -RedirectStandardError $diagnostics
    if (!$proc.WaitForExit(155000)) { throw 'Standard user check timed out' }
    $proc.WaitForExit()
    Get-Content -LiteralPath $proof
    Get-Content -LiteralPath $diagnostics
    if ($proc.ExitCode -ne 0 -or !(Select-String -Path $proof -SimpleMatch 'Standard owner, strict frames')) { throw 'Standard user checks failed' }
    $profile = Get-CimInstance Win32_UserProfile | Where-Object SID -eq $user.SID.Value
    if (!$profile.LocalPath) { throw 'Cannot find standard owner outputs' }
    $shots = @(Get-ChildItem -Path (Join-Path $profile.LocalPath 'AppData/Local/Temp/click-*.png') -File)
    if ($shots.Count -ne 8) { throw 'Missing P4-06 click evidence' }
    $folder = New-Item -ItemType Directory -Path "$env:RUNNER_TEMP/click-windows"
    Copy-Item -LiteralPath $shots.FullName -Destination $folder
    Copy-Item -LiteralPath $proof -Destination $folder
    & "$OutDir\guard-test.exe" foreign-owner
    if ($LASTEXITCODE) { throw 'Former owner ACL retained' }
    & "$OutDir\guard-test.exe" scm-stop
    if ($LASTEXITCODE) { throw 'Standard user service check failed to stop' }
} finally {
    Set-ItemProperty -Path $registry -Name OwnerSid -Value $initial
    Remove-LocalUser -SID $user.SID
    $secret.Dispose()
}
