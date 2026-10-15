param([string]$SevenZip = '')
$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path -Parent $PSScriptRoot
$taskVersion = (Get-Content -LiteralPath (Join-Path $taskRoot 'desktop/package.json') -Raw | ConvertFrom-Json).version
$taskSetup = (Resolve-Path -LiteralPath (Join-Path $taskRoot "dist/windows/CodeWatch-$taskVersion-x64-setup.exe")).Path
if (-not $SevenZip) {
    $taskCommand = Get-Command 7z.exe -ErrorAction SilentlyContinue
    $SevenZip = if ($taskCommand) { $taskCommand.Source } else { Join-Path $env:ProgramFiles '7-Zip/7z.exe' }
}
if (-not (Test-Path -LiteralPath $SevenZip)) { throw 'Install 7-Zip or pass -SevenZip with its executable path.' }
$taskScratch = Join-Path $taskRoot ('.local/installer-payload-' + [guid]::NewGuid().ToString('N'))
$taskOuter = Join-Path $taskScratch 'setup'
$taskPayload = Join-Path $taskScratch 'app'
New-Item -ItemType Directory -Path $taskOuter, $taskPayload -Force | Out-Null
# Extract without running setup, installing anything, or replacing the user's shortcuts.
& $SevenZip x $taskSetup "-o$taskOuter" -y | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Could not extract the NSIS installer.' }
$taskArchive = Join-Path $taskOuter '$PLUGINSDIR/app-64.7z'
if (-not (Test-Path -LiteralPath $taskArchive)) { throw 'Missing Windows x64 application payload.' }
& $SevenZip x $taskArchive "-o$taskPayload" -y | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Could not extract the application payload.' }
$taskReference = (Resolve-Path -LiteralPath (Join-Path $taskRoot 'dist/windows/win-unpacked')).Path
$taskCount = 0
foreach ($taskFile in (Get-ChildItem -LiteralPath $taskReference -File -Recurse)) {
    $taskRelative = $taskFile.FullName.Substring($taskReference.Length).TrimStart('\', '/')
    $taskExtracted = Join-Path $taskPayload $taskRelative
    if (-not (Test-Path -LiteralPath $taskExtracted)) { throw "Installer is missing $taskRelative" }
    if ((Get-FileHash -LiteralPath $taskFile.FullName -Algorithm SHA256).Hash -ne (Get-FileHash -LiteralPath $taskExtracted -Algorithm SHA256).Hash) {
        throw "Installer payload differs: $taskRelative"
    }
    $taskCount++
}
& node (Join-Path $taskRoot 'scripts/verify-windows-icons.cjs') $taskSetup
if ($LASTEXITCODE -ne 0) { throw 'Installer icon verification failed.' }
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $taskRoot 'scripts/smoke-windows.ps1') -Executable (Join-Path $taskPayload 'CodeWatch.exe')
if ($LASTEXITCODE -ne 0) { throw 'The app extracted from the installer failed its packaged checks.' }
$taskResult = @{ ok = $true; filesMatch = $taskCount; installer = $taskSetup; payload = $taskPayload; extractedAppSmokePassed = $true; installedOnHost = $false }
$taskResult | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $taskScratch 'result.json') -Encoding UTF8
$taskResult
Write-Output "Installer payload verified; no installation on the host. Report: $taskScratch/result.json"
