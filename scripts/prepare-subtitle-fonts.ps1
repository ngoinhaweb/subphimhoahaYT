param([switch]$Force, [string]$Python = "python")
$ErrorActionPreference = 'Stop'
$Arguments = @((Join-Path $PSScriptRoot 'prepare-subtitle-fonts.py'))
if ($Force) { $Arguments += '--force' }
& $Python @Arguments
if ($LASTEXITCODE -ne 0) { throw "Font preparation failed." }
