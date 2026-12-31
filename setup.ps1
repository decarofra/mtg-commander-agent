# Prepara il progetto su questo PC: installa le dipendenze e scrive .mcp.json con il percorso corretto.
# Uso (dalla cartella del progetto):  powershell -ExecutionPolicy Bypass -File .\setup.ps1
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host 'uv non trovato. Installalo con:  powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"   (oppure: python -m pip install uv), poi chiudi e riapri VS Code.' -ForegroundColor Yellow
    exit 1
}

uv sync
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$exe = Join-Path $PSScriptRoot '.venv\Scripts\mtg-agent-mcp.exe'
$config = [ordered]@{
    mcpServers = [ordered]@{
        'mtg-commander' = [ordered]@{
            type    = 'stdio'
            command = $exe
            args    = @()
            env     = @{ PYTHONIOENCODING = 'utf-8' }
            tools   = @('*')
        }
    }
}
$json = $config | ConvertTo-Json -Depth 5
[System.IO.File]::WriteAllText((Join-Path $PSScriptRoot '.mcp.json'), $json, (New-Object System.Text.UTF8Encoding $false))
Write-Host "Pronto. .mcp.json punta a $exe" -ForegroundColor Green
