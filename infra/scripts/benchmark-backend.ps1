# Standalone, bounded synthetic lab; never merge with development Compose.
param(
    [ValidateRange(20, 1000)][int]$Samples = 300,
    [ValidateRange(1, 100)][int]$Warmup = 20,
    [int[]]$Concurrency = @(1, 4),
    [switch]$PauseDevelopment,
    [ValidateSet('phase4', 'phase5', 'all')][string]$Suite = 'phase4',
    [string]$OutputName = ('benchmark-' + [DateTime]::UtcNow.ToString('yyyyMMddTHHmmss') + '-' + [Guid]::NewGuid().ToString('N').Substring(0, 6)),
    [string]$AsOf = ''
)

$ErrorActionPreference = 'Stop'
if ($OutputName -notmatch '^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$') { throw 'Invalid output name' }
if (($Concurrency | Where-Object { $_ -notin @(1, 4) }).Count -gt 0) { throw 'Concurrency must be 1 or 4' }
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$outputPath = Join-Path $repoRoot ('backend/test-results/' + $OutputName)
if (Test-Path -LiteralPath $outputPath) { throw 'Output already exists; choose a fresh output name' }
New-Item -ItemType Directory -Path $outputPath -Force | Out-Null
$projectName = 'naijanews-bench-' + [Guid]::NewGuid().ToString('N').Substring(0, 12)
$composeArgs = @('compose', '-f', (Join-Path $repoRoot 'docker-compose.benchmark.yml'), '-p', $projectName)
$oldPostgres = $env:BENCHMARK_POSTGRES_PASSWORD
$oldRedis = $env:BENCHMARK_REDIS_PASSWORD
$benchmarkExit = 1
$pausedIds = @()
try {
    $env:BENCHMARK_POSTGRES_PASSWORD = [Guid]::NewGuid().ToString('N')
    $env:BENCHMARK_REDIS_PASSWORD = [Guid]::NewGuid().ToString('N')
    if ($PauseDevelopment) {
        $developmentIds = @(& docker compose -f (Join-Path $repoRoot 'docker-compose.yml') ps -a -q)
        if ($LASTEXITCODE -ne 0) { throw 'Could not enumerate development services' }
        foreach ($containerId in $developmentIds) {
            $containerMetadata = & docker inspect $containerId | ConvertFrom-Json
            if ($LASTEXITCODE -ne 0) { throw 'Could not inspect development service' }
            # Compose ps includes run --rm quality/export jobs. Never suspend
            # another invocation's one-off task as part of the development pause.
            if ($containerMetadata.Config.Labels.'com.docker.compose.oneoff' -eq 'True') { continue }
            if ($containerMetadata.State.Status -notin @('running', 'restarting')) { continue }
            # A restart loop can otherwise escape the running-only selection or
            # transition between inspect and pause. Wait for a bounded safe window.
            $pauseDeadline = [DateTime]::UtcNow.AddSeconds(90)
            $didPause = $false
            do {
                try {
                    & docker pause $containerId 2>$null | Out-Null
                    $didPause = $LASTEXITCODE -eq 0
                }
                catch { $didPause = $false }
                if ($didPause) { break }
                Start-Sleep -Milliseconds 250
            } while ([DateTime]::UtcNow -lt $pauseDeadline)
            if (-not $didPause) { throw 'Could not pause development service within 90 seconds' }
            $pausedIds += $containerId
        }
    }
    $hardware = & docker info --format '{{.NCPU}}|{{.MemTotal}}|{{.OSType}}|{{.Architecture}}|{{.KernelVersion}}|{{.ServerVersion}}|{{.ContainersRunning}}'
    if ($LASTEXITCODE -ne 0) { throw 'Docker is unavailable' }
    Set-Content -LiteralPath (Join-Path $outputPath 'host.txt') -Value $hardware -Encoding UTF8
    & docker @composeArgs up -d --wait postgres-benchmark redis-benchmark
    if ($LASTEXITCODE -ne 0) { throw 'Disposable benchmark services failed to start' }
    $runArgs = @('--suite', $Suite, '--samples', "$Samples", '--warmup', "$Warmup", '--concurrency')
    $runArgs += @($Concurrency | ForEach-Object { "$_" })
    $runArgs += @('--output', ('test-results/' + $OutputName))
    if ($AsOf) { $runArgs += @('--as-of', $AsOf) }
    & docker @composeArgs run --rm --no-deps benchmark @runArgs
    $benchmarkExit = $LASTEXITCODE
}
finally {
    try {
        & docker @composeArgs down --remove-orphans
        if ($LASTEXITCODE -ne 0) { $benchmarkExit = 1 }
    }
    finally {
        $restored = $true
        foreach ($containerId in $pausedIds) {
            & docker unpause $containerId | Out-Null
            if ($LASTEXITCODE -ne 0) { $restored = $false; $benchmarkExit = 1 }
        }
        @{ development_containers_paused = $pausedIds.Count; restored_after_run = $restored } |
            ConvertTo-Json | Set-Content -LiteralPath (Join-Path $outputPath 'host-conditions.json') -Encoding UTF8
        $env:BENCHMARK_POSTGRES_PASSWORD = $oldPostgres
        $env:BENCHMARK_REDIS_PASSWORD = $oldRedis
        Write-Output "Benchmark artifacts: $outputPath"
    }
}
exit $benchmarkExit
