# One-time setup for the AML Alert Adjudication Agent demo (Windows).
# Run via setup.bat (double-click) or:  powershell -ExecutionPolicy Bypass -File setup.ps1
Set-Location $PSScriptRoot
$Model = "qwen2.5:3b"

function Find-Ollama {
    $cmd = Get-Command ollama -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $exe = "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe"
    if (Test-Path $exe) { return $exe }
    return $null
}

Write-Host "`n[1/4] Checking Python..." -ForegroundColor Cyan
$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) {
    Write-Host "Python not found. Install Python 3.11+ from https://www.python.org/downloads/ (tick 'Add python.exe to PATH'), then run setup again." -ForegroundColor Red
    exit 1
}
python --version

Write-Host "`n[2/4] Installing Python packages..." -ForegroundColor Cyan
python -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { Write-Host "pip install failed - check your internet connection." -ForegroundColor Red; exit 1 }

Write-Host "`n[3/4] Checking Ollama (local LLM runtime)..." -ForegroundColor Cyan
$ollama = Find-Ollama
if (-not $ollama) {
    Write-Host "Ollama not found. Install it from https://ollama.com/download (or run: winget install Ollama.Ollama), then run setup again." -ForegroundColor Yellow
    Write-Host "The demo still works without it in 'Rules only' mode." -ForegroundColor Yellow
    exit 0
}
& $ollama --version

Write-Host "`n[4/4] Downloading model $Model (~1.9 GB, skipped if already present)..." -ForegroundColor Cyan
for ($i = 1; $i -le 5; $i++) {
    & $ollama pull $Model
    if ($LASTEXITCODE -eq 0) { break }
    Write-Host "Download interrupted, retrying ($i/5)..." -ForegroundColor Yellow
    Start-Sleep 3
}
& $ollama list

Write-Host "`nSetup complete. Start the demo with start_demo.bat" -ForegroundColor Green
