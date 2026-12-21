[CmdletBinding()]
param(
    [string]$Audio,
    [string]$Reference,
    [ValidateSet('small','medium','large-v3-turbo')]
    [string[]]$Models = @('small','medium','large-v3-turbo'),
    [ValidateRange(1,10)][int]$Runs=2,
    [ValidateRange(1,64)][int]$Threads=6
)
$ErrorActionPreference='Stop'
$python=Join-Path $env:LOCALAPPDATA 'AnonymizerPDF-Audio\.venv\Scripts\python.exe'
$root=Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
if (!$Audio) {
    $Audio=Join-Path $root 'work\audio\demo.wav'
    if (!$Reference) { $Reference=Join-Path $root 'work\audio\demo.txt' }
    if (!(Test-Path -LiteralPath $Audio)) { & "$PSScriptRoot\New-Demo.ps1" }
}
$arguments=@($Audio,'--runs',$Runs,'--threads',$Threads,'--models')+$Models
if ($Reference) { $arguments+=@('--reference',$Reference) }
& $python -I -B -X utf8 "$PSScriptRoot\benchmark.py" @arguments
if ($LASTEXITCODE) { throw 'Speech benchmark failed' }
