$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path -Parent $PSScriptRoot
$taskVersion = (Get-Content -LiteralPath (Join-Path $taskRoot 'desktop/package.json') -Raw | ConvertFrom-Json).version
$taskLabel = if ($taskVersion -eq '1.0.0') { 'v1.0' } else { "v$taskVersion" }
$taskOutput = Join-Path $taskRoot 'dist/windows/release'
New-Item -ItemType Directory -Path $taskOutput -Force | Out-Null
$taskFiles = @()
foreach ($taskKind in @('setup', 'portable')) {
    $taskSource = Join-Path $taskRoot "dist/windows/CodeWatch-$taskVersion-x64-$taskKind.exe"
    if (-not (Test-Path -LiteralPath $taskSource)) { throw "Build both Windows packages first: missing $taskSource" }
    $taskDestination = Join-Path $taskOutput "CodeWatch-$taskLabel-x64-$taskKind.exe"
    Copy-Item -LiteralPath $taskSource -Destination $taskDestination -Force
    $taskFiles += $taskDestination
}
$taskGuide = Join-Path $taskOutput 'START-HERE.txt'
@"
CodeWatch $taskLabel - Windows x64

Choose ONE of these files. They contain the same app.

1. CodeWatch-$taskLabel-x64-setup.exe (recommended)
   Run the setup wizard, finish installation, then open CodeWatch from Start.
   You can uninstall it later through Windows Settings > Apps.

2. CodeWatch-$taskLabel-x64-portable.exe
   Put this file in a folder you want to keep, then double-click it.
   No installer is needed. The app creates its runtime files automatically.

Quit any older CodeWatch instance from its tray menu before opening either one.
Neither option requires Python, Node, Docker, or a model API key to run.
These Windows builds are unsigned, so Windows may show a security prompt.

Getting started
Choose your project folder. Saved file changes appear automatically.
To see task explanations and completion alerts, open Connect your AI and copy
your app's generated settings into a coding tool that supports MCP.
Then ask your coding assistant to use CodeWatch while it works on the project.
Use Always on top for the compact view, or Phone view for a QR pairing link.

Help, GIF walkthroughs, and phone setup:
https://github.com/jarvis0626/CodeWatch#readme
"@ | Set-Content -LiteralPath $taskGuide -Encoding UTF8
$taskBinaryHashes = foreach ($taskFile in $taskFiles) {
    $taskHash = (Get-FileHash -LiteralPath $taskFile -Algorithm SHA256).Hash.ToLowerInvariant()
    "$taskHash  $([IO.Path]::GetFileName($taskFile))"
}
$taskHashes = Join-Path $taskOutput 'SHA256SUMS.txt'
$taskBinaryHashes | Set-Content -LiteralPath $taskHashes -Encoding ASCII
$taskArchive = Join-Path $taskOutput "CodeWatch-$taskLabel-Windows-x64.zip"
Compress-Archive -LiteralPath ($taskFiles + @($taskGuide, $taskHashes)) -DestinationPath $taskArchive -CompressionLevel NoCompression -Force
$taskArchiveHash = (Get-FileHash -LiteralPath $taskArchive -Algorithm SHA256).Hash.ToLowerInvariant()
($taskBinaryHashes + @("$taskArchiveHash  $([IO.Path]::GetFileName($taskArchive))")) | Set-Content -LiteralPath $taskHashes -Encoding ASCII
Get-Item -LiteralPath ($taskFiles + @($taskArchive, $taskHashes)) | Select-Object Name, Length
