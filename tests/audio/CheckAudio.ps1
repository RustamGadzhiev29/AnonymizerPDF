$ErrorActionPreference = 'Stop'
$root = (Resolve-Path "$PSScriptRoot\..\..").Path
$dir = Join-Path $root ('work\desktop\audio-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $dir | Out-Null
Write-Output $dir
$net = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
$flags = @('/nologo','/target:exe','/platform:x64','/codepage:65001','/define:TEST','/r:System.Xml.dll','/r:System.Core.dll','/r:System.Web.Extensions.dll','/r:System.Xaml.dll')
foreach ($dll in 'PresentationFramework','PresentationCore','WindowsBase') {
    $flags += "/r:$net\WPF\$dll.dll"
}
Push-Location -LiteralPath "$root\Anonymizer"
try {
    & "$net\csc.exe" $flags "/out:$dir\AudioUi.exe" /resource:audio\speech.py,speech.py /resource:audio\speakers.py,speakers.py /resource:audio\desktop_speech.py,desktop_speech.py /resource:core.py,core.py /resource:audio\redaction.py,redaction.py /resource:worker.py,worker.py /resource:Main.xaml,Main.xaml Desktop.cs Audio.cs TextFiles.cs Speakers.cs CopyReview.cs Review.cs LocalEngine.cs ..\tests\audio\AudioUi.cs
    if ($LASTEXITCODE) { throw 'Cannot compile test' }
    Set-Location -LiteralPath $dir
    Add-Type -AssemblyName System.Speech
    $speaker = New-Object System.Speech.Synthesis.SpeechSynthesizer
    try {
        $speaker.SelectVoiceByHints([System.Speech.Synthesis.VoiceGender]::Female,[System.Speech.Synthesis.VoiceAge]::Adult,0,[cultureinfo]::GetCultureInfo('ru-RU'))
        $speaker.SetOutputToWaveFile("$dir\sample.wav")
        $speaker.Speak('Открывается судебное заседание. Прошу всех участников проверить документы и выключить звук мобильных телефонов.')
    } finally { $speaker.Dispose() }
    & "$dir\AudioUi.exe" "$dir\sample.wav"
    if ($LASTEXITCODE) { throw 'Audio test failed' }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $zip = [IO.Compression.ZipFile]::OpenRead("$dir\check.docx")
    try {
        $reader = [IO.StreamReader]::new($zip.GetEntry('word/document.xml').Open())
        try { [xml]$doc = $reader.ReadToEnd() } finally { $reader.Dispose() }
        if (($doc.document.body.p | ForEach-Object { $_.InnerText }) -join "`r`n" -cne [IO.File]::ReadAllText("$dir\check.txt")) { throw 'DOCX mismatch' }
    } finally { $zip.Dispose() }
    Write-Output 'DOCX OK'
} finally { Pop-Location }
