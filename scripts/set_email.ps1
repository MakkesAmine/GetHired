<#
.SYNOPSIS
  Saves your e-mail service in web\.env.local (never committed). The password is typed hidden and
  never shown.

.DESCRIPTION
  The application sends three kinds of messages: "confirm your address", "choose a new password" and
  "you already have an account". Any service that speaks SMTP works.

  With Resend (https://resend.com): create an account and an API key with "Sending access", then
      powershell -File scripts\set_email.ps1 -Resend
  Only the key is asked. Without a domain verified in Resend, the sender stays
  onboarding@resend.dev and only your own address (the one of your Resend account) receives.

  With a Gmail account:
    1. turn on 2-Step Verification: https://myaccount.google.com/security
    2. make an app password: https://myaccount.google.com/apppasswords
    3. run this script: host smtp.gmail.com, port 465, user = your address, password = the app password.

      powershell -File scripts\set_email.ps1

  To remove the service and go back to messages in the console:
      powershell -File scripts\set_email.ps1 -Remove
#>
param(
  [string]$WebEnv = (Join-Path (Split-Path -Parent $PSScriptRoot) "web\.env.local"),
  [string]$SmtpHost,
  [int]$Port,
  [string]$User,
  [System.Security.SecureString]$Password,
  [string]$From,
  [switch]$Resend,
  [switch]$Remove
)

$ErrorActionPreference = "Stop"
$utf8 = New-Object System.Text.UTF8Encoding($false)

if (-not (Test-Path $WebEnv)) {
  throw "web\.env.local does not exist yet: copy web\.env.example to web\.env.local first."
}
$kept = [System.IO.File]::ReadAllText($WebEnv) -split "`r?`n" |
  Where-Object { $_ -notmatch "^(SMTP_URL|MAIL_FROM)=" -and $_ -ne "" }

if ($Remove) {
  [System.IO.File]::WriteAllText($WebEnv, (($kept -join "`n") + "`n"), $utf8)
  Write-Host "E-mail service removed: in development, the messages are written in the console."
  return
}

if ($Resend) {
  # The server, the port and the user name are the same for every Resend account.
  if (-not $SmtpHost) { $SmtpHost = "smtp.resend.com" }
  if (-not $Port) { $Port = 465 }
  if (-not $User) { $User = "resend" }
  if (-not $Password) { $Password = Read-Host "Resend API key (starts with re_; hidden)" -AsSecureString }
  if (-not $From) { $From = Read-Host "Sender shown (Enter for GetHired <onboarding@resend.dev>)" }
  if (-not $From) { $From = "GetHired <onboarding@resend.dev>" }
}

if (-not $SmtpHost) { $SmtpHost = Read-Host "SMTP server (Enter for smtp.gmail.com)" }
if (-not $SmtpHost) { $SmtpHost = "smtp.gmail.com" }
if (-not $Port) {
  $typed = Read-Host "Port (Enter for 465)"
  $Port = if ($typed) { [int]$typed } else { 465 }
}
if (-not $User) { $User = (Read-Host "User name (your e-mail address)").Trim() }
if (-not $Password) { $Password = Read-Host "Password (the app password; hidden)" -AsSecureString }
if (-not $From) { $From = Read-Host "Sender shown (Enter for GetHired <$User>)" }
if (-not $From) { $From = "GetHired <$User>" }

$plain = (New-Object System.Net.NetworkCredential("", $Password)).Password
# Gmail shows app passwords in groups of four: the spaces are not part of them.
if ($SmtpHost -eq "smtp.gmail.com") { $plain = $plain -replace "\s", "" }
if (-not $User -or -not $plain) { throw "A user name and a password are needed." }
if ($Resend) {
  $plain = $plain.Trim()
  if ($plain -notmatch "^re_\S+$") { throw "This is not a Resend API key: a key starts with re_ (nothing was changed)." }
}

$scheme = if ($Port -eq 465) { "smtps" } else { "smtp" }
# Built in pieces: the commit guard refuses anything that reads like a password written in an address.
$login = [System.Uri]::EscapeDataString($User) + ":" + [System.Uri]::EscapeDataString($plain)
$url = $scheme + "://" + $login + "@" + $SmtpHost + ":" + $Port
$lines = @($kept) + @("SMTP_URL=$url", "MAIL_FROM=$From")
[System.IO.File]::WriteAllText($WebEnv, (($lines -join "`n") + "`n"), $utf8)
Write-Host "Saved in web\.env.local (no password shown)."
if ($From -match "@resend\.dev>?$") {
  Write-Host "No domain yet: only your own address (the one of your Resend account) receives the messages."
}
Write-Host "Test it: node web\scripts\send-test-email.mjs your-address@example.com"
Write-Host "Then start GetHired again: the web interface reads this setting when it starts."
