# Run the existing suite against disposable services, never the development DB.
# Examples (from any directory):
#   ./infra/scripts/test-backend.ps1
#   ./infra/scripts/test-backend.ps1 -PytestArgs @('-m', 'integration')
param(
    [string[]]$PytestArgs = @()
)

$ErrorActionPreference = 'Stop'
if ($PytestArgs.Count -eq 0) {
    # Full regression runs must not silently omit any Phase 3 acceptance gate.
    $PytestArgs = @('--require-integration')
}
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$composeFile = Join-Path $repoRoot 'docker-compose.test.yml'
# Unique project per invocation; parallel runs cannot truncate each other's DBs.
$projectName = 'naijanews-test-' + [Guid]::NewGuid().ToString('N').Substring(0, 12)
$composeArgs = @('compose', '-f', $composeFile, '-p', $projectName)
$previousPostgresPassword = $env:TEST_POSTGRES_PASSWORD
$previousRedisPassword = $env:TEST_REDIS_PASSWORD
$testExitCode = 1

try {
    # Random hex values need no URL escaping. They are never printed or persisted.
    $env:TEST_POSTGRES_PASSWORD = [Guid]::NewGuid().ToString('N')
    $env:TEST_REDIS_PASSWORD = [Guid]::NewGuid().ToString('N')
    & docker @composeArgs up -d --wait postgres-test redis-test
    if ($LASTEXITCODE -ne 0) {
        throw 'Could not start isolated PostgreSQL/Redis test services.'
    }
    & docker @composeArgs run --rm --no-deps backend-test @PytestArgs
    $testExitCode = $LASTEXITCODE
}
finally {
    # This exact generated project owns only disposable test containers/tmpfs.
    # No -v, development compose file, or development named volume is involved.
    & docker @composeArgs down --remove-orphans
    if ($LASTEXITCODE -ne 0) {
        Write-Warning "Test project cleanup failed: $projectName"
        if ($testExitCode -eq 0) { $testExitCode = 1 }
    }
    $env:TEST_POSTGRES_PASSWORD = $previousPostgresPassword
    $env:TEST_REDIS_PASSWORD = $previousRedisPassword
}

exit $testExitCode
