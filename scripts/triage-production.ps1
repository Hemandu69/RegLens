# Rule check of the production review queue (Neon), from this computer.
#
#   1. dry run: decide every waiting obligation by rule and write the report to
#      data\triage\production-report.md (nothing changes)
#   2. after you've read the report, type yes to apply: approvals and rejections are saved
#      in document and paragraph order, each with its reason as the review note.
#      Borderline items stay in the queue for a person.
#
# Run from the repository root:   .\scripts\triage-production.ps1
#   -Recheck  instead corrects earlier rule-check decisions that the current rules decide
#             differently (a person's own decisions are never touched). Report:
#             data\triage\production-recheck.md
# It asks for the Neon connection string and keeps it only in this PowerShell process.
# Undo: /admin/review > Recent approvals > Send back to review.

param([switch]$Recheck)

$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

$secure = Read-Host "Paste the Neon connection string (postgresql://...)" -AsSecureString
$url = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
    [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))
if (-not $url) { throw "No connection string given." }
$env:DATABASE_URL = $url -replace '^postgres(ql)?://', 'postgresql+psycopg://'
$env:PYTHONIOENCODING = "utf-8"
$report = "data\triage\production-report.md"
$extra = @()
if ($Recheck) { $report = "data\triage\production-recheck.md"; $extra = @("--recheck") }

try {
    Write-Host "`n1/2  Dry run (nothing changes)" -ForegroundColor Cyan
    uv run reglens-ingest obligations triage --report $report @extra
    if ($LASTEXITCODE) { throw "the dry run failed" }

    Write-Host "`nRead $report before going on." -ForegroundColor Yellow
    $answer = Read-Host "Type yes to apply these decisions to production"
    if ($answer -ne "yes") { Write-Host "Nothing applied."; return }

    $email = Read-Host "Your RegLens admin email (the decisions are recorded under it)"
    Write-Host "`n2/2  Applying, in document and paragraph order" -ForegroundColor Cyan
    uv run reglens-ingest obligations triage --report $report @extra --apply --reviewer $email
    if ($LASTEXITCODE) { throw "applying failed" }
}
finally {
    Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
}
