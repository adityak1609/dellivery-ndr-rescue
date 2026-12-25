# Run interactively on the Windows account that provisioned the pilot.
$ErrorActionPreference = 'Stop'
$store = Join-Path (Split-Path -Parent $PSScriptRoot) '.private'
$secure = Get-Content -LiteralPath (Join-Path $store 'live-operator.dpapi') | ConvertTo-SecureString
$address = (Get-Content -LiteralPath (Join-Path $store 'pilot-ip')).Trim()
if ($address -ne '13.205.128.39') { throw 'Verify the current pilot address before using the staff token.' }
$token = [System.Net.NetworkCredential]::new('', $secure).Password
Write-Output "Paste the operator token into the sign-in field. It will be cleared from the current clipboard after 45 seconds."
Set-Clipboard -Value $token
Start-Process -FilePath "https://$address/ops?live"
Start-Sleep -Seconds 45
if ((Get-Clipboard -Raw) -eq $token) { Set-Clipboard -Value '' }
$token = $null
