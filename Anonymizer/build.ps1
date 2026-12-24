param([switch]$Test)
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
$net = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
$flags = @('/nologo','/win32icon:App.ico','/optimize+','/platform:x64','/codepage:65001','/resource:audio\speech.py,speech.py','/resource:audio\speakers.py,speakers.py','/resource:audio\desktop_speech.py,desktop_speech.py','/r:System.Xml.dll','/r:System.Core.dll','/r:System.Web.Extensions.dll','/r:System.Xaml.dll')
foreach ($dll in 'PresentationFramework','PresentationCore','WindowsBase') {
    $flags += "/r:$net\WPF\$dll.dll"
}
$flags += @('/resource:core.py,core.py','/resource:audio\redaction.py,redaction.py','/resource:worker.py,worker.py','/resource:Main.xaml,Main.xaml')
if ($Test) {
    $flags += @('/target:exe','/define:TEST','/out:..\work\desktop\UiTest.exe','..\work\desktop\UiTest.cs')
} else {
    $flags += @('/target:winexe','/out:..\outputs\AnonymizerPDF.exe')
}
& "$net\csc.exe" $flags Desktop.cs Audio.cs TextFiles.cs Speakers.cs CopyReview.cs Review.cs LocalEngine.cs
if ($LASTEXITCODE -ne 0) {throw "Compiler returned $LASTEXITCODE"}


} finally { Pop-Location }
