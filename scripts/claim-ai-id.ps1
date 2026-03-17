param(
  [Parameter(ValueFromRemainingArguments = $true)]
  [string[]]$Args
)

$ErrorActionPreference = "Stop"

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$root = Split-Path -Parent $here
$py = $null

try { $py = (Get-Command python -ErrorAction SilentlyContinue).Source } catch {}
if (-not $py) {
  try { $py = (Get-Command py -ErrorAction SilentlyContinue).Source } catch {}
}

if ($py) {
  # Improve odds of readable output on Windows terminals.
  try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}
  $env:PYTHONUTF8 = "1"
  $env:PYTHONIOENCODING = "utf-8"
  $env:PYTHONDONTWRITEBYTECODE = "1"

  $cmdArgs = $Args
  if (-not $cmdArgs -or $cmdArgs.Count -eq 0) { $cmdArgs = @("status") }
  & $py (Join-Path $root "src\\claim_ai_id.py") @cmdArgs
  exit $LASTEXITCODE
}

# Fallback (no Python): run legacy implementation.
Write-Output "Info: Python not found. Falling back to legacy PowerShell implementation (scripts\\legacy\\claim-ai-id.ps1)."
& powershell -ExecutionPolicy Bypass -File (Join-Path $here "legacy\\claim-ai-id.ps1") @Args
exit $LASTEXITCODE
