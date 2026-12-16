<#
.SYNOPSIS
  Makes a new random password for the local database and saves it in .env.

.DESCRIPTION
  The password of the local database (docker-compose.yml) is not written in the repository: it
  lives in .env as GETHIRED_DB_PASSWORD, which Git never sees. Run this once, from the project
  folder:

      powershell -File scripts\set_db_password.ps1

  - If the database container exists, its password is changed in place (the data stays).
  - If it does not exist yet, only .env is written: `docker compose up -d --wait` then creates the
    database with that password.
  - The password is never printed.
#>
param(
    [string]$EnvFile = (Join-Path (Split-Path -Parent $PSScriptRoot) ".env"),
    [string]$Container = "gethired-db",
    [string]$User = "gethired",
    [string]$Database = "gethired"
)

$ErrorActionPreference = "Stop"

# 24 random bytes, written with letters, digits, "-" and "_": safe in a URL and in SQL.
$bytes = New-Object byte[] 24
[System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
$password = [Convert]::ToBase64String($bytes).TrimEnd("=").Replace("+", "-").Replace("/", "_")

$exists = docker ps -a --filter "name=^/$Container$" --format "{{.Names}}"
if ($exists) {
    $running = docker ps --filter "name=^/$Container$" --format "{{.Names}}"
    if (-not $running) {
        Write-Host "Starting the container $Container..."
        docker start $Container | Out-Null
    }
    for ($try = 0; $try -lt 30; $try++) {
        docker exec $Container pg_isready -U $User -d $Database 2>$null | Out-Null
        if ($LASTEXITCODE -eq 0) { break }
        Start-Sleep -Seconds 1
    }
    if ($LASTEXITCODE -ne 0) { throw "The database in $Container does not answer: nothing was changed." }
    # The command goes in through the standard input: it is not on any command line.
    "ALTER USER $User PASSWORD '$password';" |
        docker exec -i $Container psql -U $User -d $Database -v ON_ERROR_STOP=1 | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "The password of the database was not changed: .env is untouched." }
    Write-Host "The password of the database in $Container was changed (its data is untouched)."
} else {
    Write-Host "No container named $Container yet: only .env is written."
}

# .env: the old line goes, the new one comes at the end; the other lines stay as they are.
$text = if (Test-Path $EnvFile) { [System.IO.File]::ReadAllText($EnvFile) } else { "" }
$text = [regex]::Replace($text, "(?m)^GETHIRED_DB_PASSWORD=.*(\r?\n|$)", "")
$newline = if ($text.Contains("`r`n")) { "`r`n" } else { "`n" }
if ($text.Length -gt 0 -and -not $text.EndsWith("`n")) { $text += $newline }
$text += "GETHIRED_DB_PASSWORD=$password$newline"
[System.IO.File]::WriteAllText($EnvFile, $text, (New-Object System.Text.UTF8Encoding($false)))
Write-Host "The new password is saved in $EnvFile (GETHIRED_DB_PASSWORD)."
if (-not $exists) { Write-Host "Next: docker compose up -d --wait" }
