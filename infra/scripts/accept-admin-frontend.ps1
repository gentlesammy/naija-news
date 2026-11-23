param(
    [string]$BackendImage = 'naijanews-backend:dev',
    [string]$ContainerBrowserImage
)
$ErrorActionPreference = 'Stop'
$taskArguments = @('--backend-image', $BackendImage)
if ($ContainerBrowserImage) {
    $taskArguments += @('--container-browser-image', $ContainerBrowserImage)
}
& python (Join-Path $PSScriptRoot 'accept-admin-frontend.py') @taskArguments
exit $LASTEXITCODE
