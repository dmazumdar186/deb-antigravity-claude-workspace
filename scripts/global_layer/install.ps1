# install.ps1 - install / refresh the global (user-level) hook layer on Windows.
#   Same result as install.sh (which it runs under Git Bash, the shell Claude Code on Windows uses for hooks):
#   copies dispatch.sh + dispatch_run.py to %USERPROFILE%\.claude\global_layer\, MERGES the generated hooks/env
#   into %USERPROFILE%\.claude\settings.json (backup on change, other settings kept), records the workspace
#   path and the VERSION stamp. Re-runs converge.
# Usage (from the workspace root):  powershell -ExecutionPolicy Bypass -File scripts\global_layer\install.ps1 [-Quiet]
# Directive: directives/infrastructure/global_layer.md
param([switch]$Quiet)
$ErrorActionPreference = 'Stop'

$src = Split-Path -Parent $MyInvocation.MyCommand.Path
$ws = if ($env:GJ_WORKSPACE) { $env:GJ_WORKSPACE } else { (Resolve-Path (Join-Path $src '..\..')).Path }
$cfg = if ($env:CLAUDE_CONFIG_DIR) { $env:CLAUDE_CONFIG_DIR } else { Join-Path $env:USERPROFILE '.claude' }

# Git Bash, not WSL's bash.exe in System32 (that one cannot see C:\ paths the same way)
$bash = $null
foreach ($c in @("$env:ProgramFiles\Git\bin\bash.exe", "${env:ProgramFiles(x86)}\Git\bin\bash.exe",
                 "$env:LOCALAPPDATA\Programs\Git\bin\bash.exe")) {
    if ($c -and (Test-Path $c)) { $bash = $c; break }
}
if (-not $bash) {
    $cmd = Get-Command bash.exe -ErrorAction SilentlyContinue | Where-Object { $_.Source -notmatch 'System32' } | Select-Object -First 1
    if ($cmd) { $bash = $cmd.Source }
}
if (-not $bash) { throw 'Git Bash not found: install Git for Windows (Claude Code hooks need it), then re-run.' }

# forward slashes: valid for Windows programs and for Git Bash alike
$env:GJ_WORKSPACE = ($ws -replace '\\', '/')
$env:CLAUDE_CONFIG_DIR = ($cfg -replace '\\', '/')
$script = (Join-Path $src 'install.sh') -replace '\\', '/'
$args2 = @($script)
if ($Quiet) { $args2 += '--quiet' }
& $bash @args2
if ($LASTEXITCODE -ne 0) { throw "install.sh failed with exit code $LASTEXITCODE" }
if (-not $Quiet) { Write-Host "[global_layer] settings: $cfg\settings.json" }
