# Run from this repository. Local development is restricted to loopback.
param([int]$Port = 8787)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$python = (Resolve-Path -LiteralPath '.venv\Scripts\python.exe').Path
if (-not $env:TMS_BASE_URL) { throw 'Set TMS_BASE_URL to the sandbox origin.' }
New-Item -Force -ItemType Directory -Path '.private' | Out-Null
$keyFile = Join-Path $PWD '.private\local-secret.dpapi'
if (-not $env:RESCUE_SECRET) {
    if (-not (Test-Path -LiteralPath $keyFile)) {
        $generated = & $python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
        if ($LASTEXITCODE -ne 0) { throw 'Key generation failed.' }
        ConvertTo-SecureString -AsPlainText -Force -String $generated | ConvertFrom-SecureString |
            Set-Content -LiteralPath $keyFile -Encoding Ascii
    }
    $wrapped = (Get-Content -LiteralPath $keyFile | ConvertTo-SecureString)
    $env:RESCUE_SECRET = [System.Net.NetworkCredential]::new('', $wrapped).Password
}
$env:ENABLE_EVAL_HOOKS = 'true'
$env:ENABLE_DEMO = 'true'
$env:PYTHONUTF8 = '1'
$server = Start-Process -WindowStyle Hidden -FilePath $python -WorkingDirectory $PWD -ArgumentList @(
    '-m','uvicorn','main:app','--host','127.0.0.1','--port',"$Port",'--no-access-log','--no-proxy-headers'
) -RedirectStandardError ".private\uvicorn-$Port.log" -RedirectStandardOutput ".private\stdout-$Port.log" -PassThru
$ok = $false
for ($i = 0; $i -lt 35; $i++) {
    Start-Sleep -Milliseconds 300
    if ($server.HasExited) {throw "Server stopped. Check .private\uvicorn-$Port.log."}
    try {
        $ok = (Invoke-RestMethod -Uri "http://127.0.0.1:$Port/healthz" -TimeoutSec 2).status -eq "ok"
        if ($ok) { break }
    } catch { continue }
}
if (-not $ok) { throw 'Server health check failed.' }
Write-Output "Healthy at http://127.0.0.1:$Port/ (PID $($server.Id))"
