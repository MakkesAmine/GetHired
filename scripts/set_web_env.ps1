<#
.SYNOPSIS
  Writes web\.env.local, the settings of the web interface, without printing any secret.

.DESCRIPTION
  The interface needs three secrets and a database address. None of them is written in the repository.

    - AUTH_SECRET: signs the tokens that the interface sends to the API. It must be the SAME value as the
      API's. If .env has none yet, a new one is added there (so that the API and the interface agree).
    - BETTER_AUTH_SECRET: signs the sessions. Made once, then kept (a new one would sign everybody out).
    - AUTH_DATABASE_URL: the local database of docker-compose.yml (user "gethired", database "gethired"),
      with the password GETHIRED_DB_PASSWORD from .env. The tables of the sign-in live in their own
      schema, "auth", that the API never touches.

  SMTP_URL and MAIL_FROM (the e-mail service) are kept if you already wrote them in web\.env.local; the
  script never makes them up.

      powershell -File scripts\set_web_env.ps1

  Run it again whenever: it keeps what is already there and only fills what is missing.
#>
param(
  [string]$RootEnv = (Join-Path (Split-Path -Parent $PSScriptRoot) ".env"),
  [string]$WebEnv = (Join-Path (Split-Path -Parent $PSScriptRoot) "web\.env.local")
)

$ErrorActionPreference = "Stop"
$utf8 = New-Object System.Text.UTF8Encoding($false)

function New-Secret([int]$bytes = 36) {
  $data = New-Object byte[] $bytes
  [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($data)
  [Convert]::ToBase64String($data).TrimEnd("=").Replace("+", "-").Replace("/", "_")
}

function Read-Setting([string]$path, [string]$name) {
  if (-not (Test-Path $path)) { return $null }
  $match = [regex]::Match([System.IO.File]::ReadAllText($path), "(?m)^$name=(.*?)\r?$")
  if ($match.Success -and $match.Groups[1].Value.Trim() -ne "") { return $match.Groups[1].Value.Trim() }
  return $null
}

# 1. AUTH_SECRET: one value, shared with the API.
$authSecret = Read-Setting $RootEnv "AUTH_SECRET"
if (-not $authSecret) {
  $authSecret = New-Secret 36
  $text = if (Test-Path $RootEnv) { [System.IO.File]::ReadAllText($RootEnv) } else { "" }
  $newline = if ($text.Contains("`r`n")) { "`r`n" } else { "`n" }
  if ($text.Length -gt 0 -and -not $text.EndsWith("`n")) { $text += $newline }
  $text += "AUTH_SECRET=$authSecret$newline"
  [System.IO.File]::WriteAllText($RootEnv, $text, $utf8)
  Write-Host "AUTH_SECRET was missing: a new one is saved in .env (the API will use it too)."
}

# 2. The password of the database.
$dbPassword = Read-Setting $RootEnv "GETHIRED_DB_PASSWORD"
if (-not $dbPassword) {
  throw "GETHIRED_DB_PASSWORD is not in .env: run scripts\set_db_password.ps1 first."
}

# 3. What is already in web\.env.local is kept.
$session = Read-Setting $WebEnv "BETTER_AUTH_SECRET"
if (-not $session) { $session = New-Secret 36 }
$smtp = Read-Setting $WebEnv "SMTP_URL"
$from = Read-Setting $WebEnv "MAIL_FROM"
$site = Read-Setting $WebEnv "SITE_URL"
if (-not $site) { $site = "http://localhost:3000" }
$api = Read-Setting $WebEnv "API_URL"
if (-not $api) { $api = "http://127.0.0.1:8000" }

$escaped = [System.Uri]::EscapeDataString($dbPassword)
$lines = @(
  "# Written by scripts\set_web_env.ps1. Never committed.",
  "API_URL=$api",
  "SITE_URL=$site",
  "AUTH_SECRET=$authSecret",
  "BETTER_AUTH_SECRET=$session",
  ("AUTH_DATABASE_URL=" + "postgresql://gethired" + ":" + $escaped + "@127.0.0.1:5434/gethired"),
  "TRUST_PROXY_HEADERS=false"
)
if ($smtp) { $lines += "SMTP_URL=$smtp" }
if ($from) { $lines += "MAIL_FROM=$from" }
[System.IO.File]::WriteAllText($WebEnv, (($lines -join "`n") + "`n"), $utf8)
Write-Host "The settings of the interface are saved in $WebEnv (no secret is shown)."
if (-not $smtp) { Write-Host "No e-mail service yet: in development, the messages are written in the console of the interface." }
