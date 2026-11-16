param([switch]$SkipBuild)
$ErrorActionPreference = 'Stop'
$taskArguments = @((Join-Path $PSScriptRoot 'accept-public-frontend.py'))
if ($SkipBuild) { $taskArguments += '--skip-build' }
& python @taskArguments
exit $LASTEXITCODE
