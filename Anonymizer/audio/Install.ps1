[CmdletBinding()]
param([string]$Python = 'python.exe', [Alias('TurboOnly')][switch]$AppOnly)
$ErrorActionPreference = 'Stop'
$base = Join-Path $env:LOCALAPPDATA 'AnonymizerPDF-Audio'
$envDir = Join-Path $base '.venv'
$engine = Join-Path $envDir 'Scripts\python.exe'
if (!(Test-Path -LiteralPath $engine)) {
    & $Python -I -c "import sys;sys.exit(0 if sys.version_info[:2]==(3,12) and sys.maxsize>2**32 else 1)"
    if ($LASTEXITCODE) {throw 'Provide the path to Python 3.12 x64 using -Python'}
    & $Python -I -m venv $envDir
    if ($LASTEXITCODE) {throw 'Could not create the isolated speech environment'}
}
& $engine -I -m pip install --disable-pip-version-check --only-binary=:all: --index-url https://pypi.org/simple -r "$PSScriptRoot\requirements.lock"
if ($LASTEXITCODE) {throw 'Speech dependencies failed'}
& $engine -I -m pip check
if ($LASTEXITCODE) {throw 'Incompatible packages'}
$modelArgs = @()
# Small and Medium are only used in benchmarks.
if ($AppOnly) { $modelArgs = @('--models','gigaam-v4','large-v3-turbo','speaker-segmentation','speaker-embedding') }
& $engine -I -B -X utf8 "$PSScriptRoot\install_models.py" @modelArgs
if ($LASTEXITCODE) {throw 'Incomplete speech models'}
