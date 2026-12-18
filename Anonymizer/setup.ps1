$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    $net = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
    $flags = @('/nologo','/optimize+','/platform:x64','/codepage:65001','/win32icon:App.ico','/target:winexe','/r:System.Core.dll','/r:System.IO.Compression.dll','/r:System.Drawing.dll','/r:System.Windows.Forms.dll','/r:Microsoft.CSharp.dll','/resource:..\work\desktop\components.zip,components','/resource:..\work\desktop\application.zip,application','/out:..\outputs\AnonymizerPDF_Setup.exe')
    & "$net\csc.exe" $flags Setup.cs
    if ($LASTEXITCODE -ne 0) {throw "Compiler returned $LASTEXITCODE"}
} finally {Pop-Location}
