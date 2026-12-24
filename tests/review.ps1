param([ValidateSet('transfer','mixed','copies')][string]$Sample='transfer')
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$fixture = Join-Path $root "work\quality\validation\input\$Sample.pdf"
if (!(Test-Path -LiteralPath $fixture)) { throw 'Generate the synthetic validation set first with tests/quality/validation.py' }
$folder = Join-Path $root ('work\desktop\review-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $folder | Out-Null
Write-Output $folder
$net = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
$runner = Join-Path $folder 'ReviewUi.exe'
$flags = @('/nologo','/target:exe','/platform:x64','/codepage:65001','/define:TEST','/resource:audio\speech.py,speech.py','/resource:audio\speakers.py,speakers.py','/resource:audio\desktop_speech.py,desktop_speech.py','/r:System.Xml.dll','/r:System.Core.dll','/r:System.Web.Extensions.dll','/r:System.Xaml.dll')
foreach ($dll in 'PresentationFramework','PresentationCore','WindowsBase') {
    $flags += "/r:$net\WPF\$dll.dll"
}
Push-Location -LiteralPath (Join-Path $root 'Anonymizer')
try {
    & "$net\csc.exe" $flags "/out:$runner" /resource:core.py,core.py /resource:audio\redaction.py,redaction.py /resource:worker.py,worker.py /resource:Main.xaml,Main.xaml Desktop.cs Audio.cs TextFiles.cs Speakers.cs CopyReview.cs Review.cs LocalEngine.cs ..\tests\ReviewUi.cs
    if ($LASTEXITCODE) { throw 'Failed to compile UI test' }
    Set-Location -LiteralPath $folder
    & $runner $fixture
    if ($LASTEXITCODE) { throw 'Failed UI test' }
} finally { Pop-Location }
