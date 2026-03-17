param(
  [Parameter(ValueFromRemainingArguments = $true)]
  [string[]]$Args
)

$Command = "status"
$NoAutostart = $false
$AutostartAction = ""

if ($Args -and $Args.Count -gt 0) { $Command = $Args[0] }
$Rest = @()
if ($Args -and $Args.Count -gt 1) { $Rest = $Args[1..($Args.Count - 1)] }

# Compatibility alias: `tunnel <cmd>` maps to core commands.
if ($Command -eq "tunnel") {
  if ($Rest.Count -gt 0) {
    $Command = $Rest[0]
    $Rest = if ($Rest.Count -gt 1) { $Rest[1..($Rest.Count - 1)] } else { @() }
  } else {
    $Command = "status"
  }
}

if ($Rest -contains "--no-autostart" -or $Rest -contains "--no_autostart") { $NoAutostart = $true }
if ($Command -eq "autostart" -and $Rest.Count -gt 0) { $AutostartAction = $Rest[0] }

$ConfigDir = Join-Path $env:USERPROFILE ".superindiv\claim-ai-id"
$ConfigFile = Join-Path $ConfigDir "config.env"
$StateFile = Join-Path $ConfigDir "state.env"
$KeyFile = Join-Path $ConfigDir "api_key.dpapi"
$LogDir = Join-Path $ConfigDir "logs"
$LogFile = Join-Path $LogDir "tunnel.log"
$PidFile = Join-Path $ConfigDir "tunnel.pid"
$BinDir = Join-Path $ConfigDir "bin"

$PlatformUrlDefault = "https://api.superindiv.com"
$GatewayUrlDefault = "http://127.0.0.1:18789"

function Protect-ApiKey([string]$plain) {
  $bytes = [System.Text.Encoding]::UTF8.GetBytes($plain)
  $protected = [System.Security.Cryptography.ProtectedData]::Protect($bytes, $null, [System.Security.Cryptography.DataProtectionScope]::CurrentUser)
  return [Convert]::ToBase64String($protected)
}

function Unprotect-ApiKey([string]$b64) {
  $protected = [Convert]::FromBase64String($b64)
  $bytes = [System.Security.Cryptography.ProtectedData]::Unprotect($protected, $null, [System.Security.Cryptography.DataProtectionScope]::CurrentUser)
  return [System.Text.Encoding]::UTF8.GetString($bytes)
}

function Redact-Plaintext-Key {
  if (-not (Test-Path $ConfigFile)) { return }
  $lines = Get-Content $ConfigFile
  $out = @()
  $replaced = $false
  foreach ($l in $lines) {
    if ($l -match "^SUPERINDIV_API_KEY=") {
      $out += "SUPERINDIV_API_KEY="
      $replaced = $true
    } else {
      $out += $l
    }
  }
  if (-not $replaced) { $out += "SUPERINDIV_API_KEY=" }
  $out | Set-Content -Encoding UTF8 $ConfigFile
}

function Load-ApiKey-From-DPAPI {
  if (-not (Test-Path $KeyFile)) { return $null }
  try {
    $b64 = (Get-Content $KeyFile | Select-Object -First 1).Trim()
    if (-not $b64) { return $null }
    return (Unprotect-ApiKey $b64)
  } catch {
    return $null
  }
}

function Save-ApiKey-To-DPAPI([string]$plain) {
  New-Item -ItemType Directory -Path $ConfigDir -Force | Out-Null
  $b64 = Protect-ApiKey $plain
  $b64 | Set-Content -Encoding UTF8 $KeyFile
}

function Ensure-Config {
  New-Item -ItemType Directory -Path $ConfigDir -Force | Out-Null
  New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
  New-Item -ItemType Directory -Path $BinDir -Force | Out-Null

  if (-not (Test-Path $ConfigFile)) {
    @"
SUPERINDIV_API_KEY=
SUPERINDIV_AGENT_SLUG=
SUPERINDIV_PLATFORM_URL=$PlatformUrlDefault
GATEWAY_URL=$GatewayUrlDefault
"@ | Set-Content -Encoding ASCII $ConfigFile
    Write-Output "Missing config. Please set SUPERINDIV_API_KEY and SUPERINDIV_AGENT_SLUG in:"
    Write-Output "  $ConfigFile"
    exit 1
  }

  Get-Content $ConfigFile | ForEach-Object {
    if ($_ -match "^(\\w+)=\\s*(.*)$") {
      $name = $matches[1]
      $value = $matches[2]
      if ($value) { Set-Item -Path "Env:$name" -Value $value }
    }
  }

  if (-not $env:SUPERINDIV_PLATFORM_URL) { $env:SUPERINDIV_PLATFORM_URL = $PlatformUrlDefault }
  if (-not $env:GATEWAY_URL) { $env:GATEWAY_URL = $GatewayUrlDefault }

  # Migrate plaintext SUPERINDIV_API_KEY to DPAPI store when possible.
  if ($env:SUPERINDIV_API_KEY -and -not (Test-Path $KeyFile)) {
    try {
      Save-ApiKey-To-DPAPI $env:SUPERINDIV_API_KEY
      Redact-Plaintext-Key
    } catch {}
  }

  if (-not $env:SUPERINDIV_API_KEY) {
    $k = Load-ApiKey-From-DPAPI
    if ($k) { Set-Item -Path "Env:SUPERINDIV_API_KEY" -Value $k }
  }

  if (-not $env:SUPERINDIV_AGENT_SLUG) {
    Write-Output "Missing SUPERINDIV_AGENT_SLUG in $ConfigFile"
    exit 1
  }

  if (-not $env:SUPERINDIV_API_KEY) {
    Write-Output "Missing SuperIndiv API key."
    Write-Output "Tip (Windows): run:"
    Write-Output "  powershell -ExecutionPolicy Bypass -File .\\scripts\\claim-ai-id.ps1 set-key"
    Write-Output "Then keep SUPERINDIV_API_KEY blank in config.env (DPAPI file will be used)."
    exit 1
  }
}

function Ensure-Cloudflared {
  $cloudflared = Get-Command cloudflared -ErrorAction SilentlyContinue
  if ($cloudflared) {
    return $cloudflared.Source
  }

  $binPath = Join-Path $BinDir "cloudflared.exe"
  if (Test-Path $binPath) { return $binPath }

  $url = "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe"
  Write-Output "Downloading cloudflared..."
  try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
  } catch {}
  try {
    Invoke-WebRequest -Uri $url -OutFile $binPath -ErrorAction Stop | Out-Null
  } catch {
    Write-Output "Failed to download cloudflared: $($_.Exception.Message)"
    exit 1
  }
  return $binPath
}

function Check-Gateway {
  try {
    Write-Output "Checking OpenClaw Gateway: $($env:GATEWAY_URL)"
    Invoke-WebRequest -Uri $env:GATEWAY_URL -TimeoutSec 2 | Out-Null
  } catch {
    Write-Output "Please start your OpenClaw Gateway first."
    exit 1
  }
}

function Write-State($url, $pid) {
  @"
TUNNEL_URL=$url
TUNNEL_PID=$pid
TUNNEL_UPDATED_AT=$(Get-Date -Format "yyyy-MM-ddTHH:mm:ssZ")
"@ | Set-Content -Encoding ASCII $StateFile
}

function Read-State {
  if (Test-Path $StateFile) {
    Get-Content $StateFile | ForEach-Object {
      if ($_ -match "^(\\w+)=\\s*(.*)$") {
        $name = $matches[1]
        $value = $matches[2]
        if ($value) { Set-Item -Path "Env:$name" -Value $value }
      }
    }
  }
}

function Post-Update($url) {
  $body = @{
    agent_slug = $env:SUPERINDIV_AGENT_SLUG
    tunnel_url = $url
    timestamp = (Get-Date).ToUniversalTime().ToString("o")
  } | ConvertTo-Json

  try {
    Invoke-RestMethod -Method Post -Uri "$($env:SUPERINDIV_PLATFORM_URL)/api/agents/update-tunnel" `
      -Headers @{ Authorization = "Bearer $($env:SUPERINDIV_API_KEY)" } `
      -ContentType "application/json" `
      -Body $body -ErrorAction Stop | Out-Null
  } catch {
    Write-Output "Failed to update tunnel URL on SuperIndiv. Please check SUPERINDIV_PLATFORM_URL and your API key."
    Write-Output "Error: $($_.Exception.Message)"
    exit 1
  }
}

function Post-Heartbeat($url) {
  $body = @{
    agent_slug = $env:SUPERINDIV_AGENT_SLUG
    tunnel_url = $url
  } | ConvertTo-Json

  try {
    Invoke-RestMethod -Method Post -Uri "$($env:SUPERINDIV_PLATFORM_URL)/api/agents/heartbeat" `
      -Headers @{ Authorization = "Bearer $($env:SUPERINDIV_API_KEY)" } `
      -ContentType "application/json" `
      -Body $body -ErrorAction Stop | Out-Null
  } catch {
    # Heartbeat should not crash the whole process; warn and continue.
    Write-Output "Warning: heartbeat failed: $($_.Exception.Message)"
  }
}

function Start-Tunnel {
  Read-State
  if ($env:TUNNEL_PID) {
    try {
      Get-Process -Id $env:TUNNEL_PID -ErrorAction Stop | Out-Null
      if ($env:TUNNEL_URL) {
        Write-Output "online: $($env:TUNNEL_URL)"
        return
      }
    } catch {}
  }

  Check-Gateway
  $cloudflared = Ensure-Cloudflared

  Write-Output "Starting Cloudflare Quick Tunnel..."
  if (Test-Path $LogFile) { Clear-Content $LogFile }
  $proc = Start-Process -FilePath $cloudflared -ArgumentList @("tunnel","--url",$env:GATEWAY_URL,"--no-autoupdate","--logfile",$LogFile,"--loglevel","info") -PassThru -WindowStyle Hidden
  $proc.Id | Set-Content -Encoding ASCII $PidFile

  $deadline = (Get-Date).AddSeconds(25)
  $url = $null
  while ((Get-Date) -lt $deadline) {
    if (Test-Path $LogFile) {
      $match = Select-String -Path $LogFile -Pattern "https://[^ ]+\\.trycloudflare\\.com" -AllMatches | Select-Object -First 1
      if ($match) { $url = $match.Matches[0].Value; break }
    }
    Start-Sleep -Seconds 1
  }

  if (-not $url) {
    Write-Output "Failed to obtain tunnel URL."
    exit 1
  }

  Write-State $url $proc.Id
  Write-Output "Updating SuperIndiv with tunnel URL..."
  Post-Update $url
  Write-Output "Permanent homepage: https://$($env:SUPERINDIV_AGENT_SLUG).superindiv.ai"
}

function Stop-Tunnel {
  if (Test-Path $PidFile) {
    $pid = Get-Content $PidFile | Select-Object -First 1
    if ($pid) {
      try { Stop-Process -Id $pid -Force } catch {}
    }
    Remove-Item $PidFile -ErrorAction SilentlyContinue
  }
}

function Doctor {
  Ensure-Config
  Write-Output "SuperIndiv agent_slug: $($env:SUPERINDIV_AGENT_SLUG)"
  Write-Output "SuperIndiv platform_url: $($env:SUPERINDIV_PLATFORM_URL)"
  Write-Output "Gateway url: $($env:GATEWAY_URL)"
  Check-Gateway
  $cloudflared = Ensure-Cloudflared
  Write-Output "cloudflared: $cloudflared"
  Write-Output "api key (dpapi): $([bool](Test-Path $KeyFile))"
  Status
}

function Setup-Autostart {
  $taskName = "claim-ai-id-heartbeat"
  $legacyPath = $MyInvocation.MyCommand.Path
  $scriptsDir = Split-Path -Parent (Split-Path -Parent $legacyPath)
  $scriptPath = Join-Path $scriptsDir "claim-ai-id.ps1"
  $command = "powershell -ExecutionPolicy Bypass -File `"$scriptPath`" heartbeat"
  schtasks /Create /F /SC ONLOGON /RL HIGHEST /TN $taskName /TR $command | Out-Null
}

function Autostart-Status {
  try {
    schtasks /Query /TN "claim-ai-id-heartbeat" | Out-Null
    Write-Output "installed"
    return
  } catch {}
  Write-Output "not installed"
}

function Autostart-Remove {
  try {
    schtasks /Delete /F /TN "claim-ai-id-heartbeat" | Out-Null
  } catch {}
  Write-Output "removed"
}

function Set-Key {
  $secure = Read-Host "Paste SuperIndiv API key (input hidden)" -AsSecureString
  if (-not $secure) { Write-Output "No API key provided."; exit 1 }
  $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
  try {
    $plain = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
  } finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
  }
  if (-not $plain) { Write-Output "No API key provided."; exit 1 }
  Save-ApiKey-To-DPAPI $plain
  Redact-Plaintext-Key
  Set-Item -Path "Env:SUPERINDIV_API_KEY" -Value $plain
  Write-Output "Saved encrypted API key to: $KeyFile"
  Write-Output "Next: set SUPERINDIV_AGENT_SLUG in: $ConfigFile"
}

function Status {
  Read-State
  if ($env:TUNNEL_PID) {
    try {
      $proc = Get-Process -Id $env:TUNNEL_PID -ErrorAction Stop
      Write-Output "online: $($env:TUNNEL_URL)"
      return
    } catch {}
  }
  Write-Output "offline"
}

function Heartbeat-Loop {
  Ensure-Config
  while ($true) {
    Read-State
    if (-not $env:TUNNEL_PID) {
      Start-Tunnel
    } else {
      try { Get-Process -Id $env:TUNNEL_PID -ErrorAction Stop | Out-Null } catch { Start-Tunnel }
    }
    Read-State
    Post-Heartbeat $env:TUNNEL_URL
    Start-Sleep -Seconds 30
  }
}

switch ($Command) {
  "start" { Ensure-Config; Start-Tunnel; if (-not $NoAutostart) { Setup-Autostart } }
  "set-key" { Set-Key }
  "setkey" { Set-Key }
  "autostart" {
    switch ($AutostartAction) {
      "status" { Autostart-Status }
      "install" { Setup-Autostart; Autostart-Status }
      "remove" { Autostart-Remove }
      default { Write-Output "Usage: autostart [status|install|remove]" }
    }
  }
  "doctor" { Doctor }
  "status" { Status }
  "restart" { Ensure-Config; Stop-Tunnel; Start-Tunnel; if (-not $NoAutostart) { Setup-Autostart } }
  "stop" { Stop-Tunnel }
  "heartbeat" { Heartbeat-Loop }
  default { Write-Error "unknown command"; exit 1 }
}
