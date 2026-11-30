# Bring the production database (Neon) up to date from this computer.
#
#   1. migrate the schema (alembic upgrade head)
#   2. attach the PDFs saved by hand in data\raw\inbox (rbidocs blocks automated downloads)
#   3. run the daily job once: corrections (repeals, dates, scope), parse, embed, obligations
#
# Run from the repository root:   .\scripts\update-production.ps1
# It asks for the Neon connection string and keeps it only in this PowerShell process.
# Safe to run again: every step skips what is already done.

$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

$secure = Read-Host "Paste the Neon connection string (postgresql://...)" -AsSecureString
$url = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
    [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))
if (-not $url) { throw "No connection string given." }
# SQLAlchemy needs the psycopg driver named in the scheme.
$url = $url -replace '^postgres(ql)?://', 'postgresql+psycopg://'
$env:DATABASE_URL = $url

try {
    Write-Host "`n1/3  Migrating the schema" -ForegroundColor Cyan
    uv run alembic upgrade head
    if ($LASTEXITCODE) { throw "alembic failed" }

    Write-Host "`n2/3  Attaching PDFs from data\raw\inbox" -ForegroundColor Cyan
    uv run reglens-ingest import-inbox
    if ($LASTEXITCODE) { throw "import-inbox failed" }

    Write-Host "`n3/3  Corrections, parsing, embedding and obligations (the daily job)" -ForegroundColor Cyan
    uv run reglens-worker --once daily
    if ($LASTEXITCODE) { throw "the daily job failed" }

    Write-Host "`nEncrypting notes and messages still stored as plain text (needs DATA_ENCRYPTION_KEY in .env)" -ForegroundColor Cyan
    uv run reglens-ingest encrypt-at-rest
    if ($LASTEXITCODE) { throw "encrypt-at-rest failed" }

    Write-Host "`nStill waiting for a PDF (save these into data\raw\inbox and run this again):" -ForegroundColor Cyan
    uv run reglens-ingest needs-files
}
finally {
    Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
}
