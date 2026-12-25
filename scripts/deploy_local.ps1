# A self-contained, loopback-only deployment. Store locally generated secrets
# with Windows user protection so recreation reconnects to the same volume.
param([int]$Port = 8790)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
if (-not $env:TMS_BASE_URL) { throw 'Set TMS_BASE_URL to the sandbox origin.' }
New-Item -Force -ItemType Directory -Path '.private' | Out-Null

function Read-RescueLocalSecret([string]$Name) {
    $path = Join-Path $PWD ".private\compose-$Name.dpapi"
    if (-not (Test-Path -LiteralPath $path)) {
        $bytes = New-Object byte[] 32
        $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
        try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
        $generated = [Convert]::ToBase64String($bytes).Replace('+','-').Replace('/','_')
        if ($Name -eq 'database') { $generated = $generated.TrimEnd('=') }
        ConvertTo-SecureString -AsPlainText -Force -String $generated | ConvertFrom-SecureString |
            Set-Content -LiteralPath $path -Encoding Ascii
    }
    $value = (Get-Content -LiteralPath $path | ConvertTo-SecureString)
    return [System.Net.NetworkCredential]::new('', $value).Password
}

$previous = @{}
foreach ($name in @('RESCUE_SECRET','RESCUE_DB_PASSWORD','RESCUE_PORT','ENABLE_EVAL_HOOKS','OPS_TOKEN')) {
    $previous[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
}
try {
    $env:RESCUE_SECRET = Read-RescueLocalSecret application
    $env:RESCUE_DB_PASSWORD = Read-RescueLocalSecret database
    if (-not $env:OPS_TOKEN) { $env:OPS_TOKEN = Read-RescueLocalSecret operator }
    $env:RESCUE_PORT = "$Port"
    $env:ENABLE_EVAL_HOOKS = 'true'
    docker compose up --detach --build --wait --wait-timeout 120
    if ($LASTEXITCODE -ne 0) {throw 'Deployment did not become healthy.'}
    $status = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/healthz" -TimeoutSec 10
    if ($status.status -ne 'ok') {throw 'Application health check failed.'}
    Write-Output "Dellivery NDR Rescue is ready at http://127.0.0.1:$Port/"
} finally {
    foreach ($entry in $previous.GetEnumerator()) {
        [Environment]::SetEnvironmentVariable($entry.Key, $entry.Value, 'Process')
    }
}
