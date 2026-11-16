param(
    [switch]$SkipBuild,
    [string]$BrowserChannel = 'msedge'
)
$ErrorActionPreference = 'Stop'
$taskRunner = Join-Path $PSScriptRoot 'verify-refresh-stack.py'
$taskArguments = @($taskRunner, '--browser-channel', $BrowserChannel)
if ($SkipBuild) { $taskArguments += '--skip-build' }
& python @taskArguments
exit $LASTEXITCODE
