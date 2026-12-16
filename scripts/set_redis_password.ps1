<#
.SYNOPSIS
  Makes a new random password for the local Redis cache and saves it in .env.

.DESCRIPTION
  The cache (docker-compose.yml, profile "cache") is optional. Its password is not written in the
  repository: it lives in .env as GETHIRED_REDIS_PASSWORD, which Git never sees.

      powershell -File scripts\set_redis_password.ps1
      docker compose --profile cache up -d --wait

  Run it again to change the password (then recreate the cache with the same docker compose
  command). The password is never printed.
#>
param([string]$EnvFile = (Join-Path (Split-Path -Parent $PSScriptRoot) ".env"))

$ErrorActionPreference = "Stop"

$bytes = New-Object byte[] 24
[System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
$password = [Convert]::ToBase64String($bytes).TrimEnd("=").Replace("+", "-").Replace("/", "_")

$text = if (Test-Path $EnvFile) { [System.IO.File]::ReadAllText($EnvFile) } else { "" }
$text = [regex]::Replace($text, "(?m)^GETHIRED_REDIS_PASSWORD=.*(\r?\n|$)", "")
$newline = if ($text.Contains("`r`n")) { "`r`n" } else { "`n" }
if ($text.Length -gt 0 -and -not $text.EndsWith("`n")) { $text += $newline }
$text += "GETHIRED_REDIS_PASSWORD=$password$newline"
[System.IO.File]::WriteAllText($EnvFile, $text, (New-Object System.Text.UTF8Encoding($false)))
Write-Host "The new password is saved in $EnvFile (GETHIRED_REDIS_PASSWORD)."
Write-Host "Next: docker compose --profile cache up -d --wait"
