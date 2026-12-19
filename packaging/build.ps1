# Build the standalone Windows program into dist\MarkdownEverything.exe and check it.
# Usage: powershell -File packaging\build.ps1 [-Python <path to python.exe>]
param([string]$Python = 'python')

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$venv = Join-Path $root 'build\standalone-venv'
$venvPython = Join-Path $venv 'Scripts\python.exe'

function Invoke-Checked {
    & $args[0] @($args | Select-Object -Skip 1)
    if ($LASTEXITCODE -ne 0) { throw "Command failed: $args" }
}

Push-Location $root
try {
    if (Test-Path -LiteralPath $venv) { Remove-Item -LiteralPath $venv -Recurse -Force }
    Invoke-Checked $Python -m venv $venv
    Invoke-Checked $venvPython -m pip install --disable-pip-version-check '.[ocr]' 'pyinstaller==6.22.3'
    Invoke-Checked $venvPython -m PyInstaller --noconfirm --clean --log-level WARN --distpath dist --workpath build\standalone packaging\markdown-everything.spec
    # The check builds its sample PDFs with PyMuPDF. It is installed only now, so it is not in the program.
    Invoke-Checked $venvPython -m pip install --disable-pip-version-check 'pymupdf==2.2'
    Invoke-Checked $venvPython -I packaging\smoke_test.py dist\MarkdownEverything.exe
    $size = (Get-Item -LiteralPath dist\MarkdownEverything.exe).Length / 1MB
    Write-Host ('dist\MarkdownEverything.exe: {0:N0} MB' -f $size)
}
finally {
    Pop-Location
}
