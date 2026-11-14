$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
Push-Location $repoRoot
try {
    $specBefore = (Get-FileHash docs/openapi/v1.json -Algorithm SHA256).Hash
    $typesBefore = (Get-FileHash frontend/src/lib/api/schema.d.ts -Algorithm SHA256).Hash
    $runtimeBefore = (Get-FileHash frontend/src/lib/api/response-contract.json -Algorithm SHA256).Hash
    docker compose run --rm --no-deps openapi-export
    if ($LASTEXITCODE -ne 0) { throw 'OpenAPI generation failed' }
    pnpm --dir frontend types
    if ($LASTEXITCODE -ne 0) { throw 'Frontend type generation failed' }
    if ($specBefore -ne (Get-FileHash docs/openapi/v1.json -Algorithm SHA256).Hash -or
        $typesBefore -ne (Get-FileHash frontend/src/lib/api/schema.d.ts -Algorithm SHA256).Hash -or
        $runtimeBefore -ne (Get-FileHash frontend/src/lib/api/response-contract.json -Algorithm SHA256).Hash) {
        throw 'Contract regeneration changed artifacts; review them and rerun this check.'
    }
    Write-Output 'OpenAPI and generated types regenerate identically.'
}
finally { Pop-Location }
