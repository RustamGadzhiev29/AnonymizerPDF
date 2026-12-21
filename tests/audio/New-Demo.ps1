# PowerShell 7, Windows SAPI, Russian desktop voice. All data are fictional.
[CmdletBinding()]
param()
$ErrorActionPreference='Stop'
$dir=Join-Path (Split-Path $PSScriptRoot -Parent | Split-Path -Parent) 'work\audio'
New-Item -ItemType Directory -Path $dir -Force | Out-Null
$target=Join-Path $dir 'demo.wav'
$reference=Join-Path $dir 'demo.txt'
if ((Test-Path -LiteralPath $target) -or (Test-Path -LiteralPath $reference)) {throw 'Demo already exists.'}
$lines=@(
'Прошу всех встать. Судебное заседание объявляется открытым.'
'Рассматривается гражданское дело по иску Анны Сергеевны Орловой к Виктору Андреевичу Соколову о взыскании задолженности по договору займа.'
'Секретарь, доложите о явке участников процесса.'
'В судебное заседание явились истец, представитель ответчика и свидетель Николай Павлович Власов.'
'Ответчик извещён надлежащим образом. Ходатайство об отложении рассмотрения дела в суд не поступало.'
'Представитель ответчика, вы признаёте исковые требования?'
'Нет, не признаю. Денежные средства были возвращены в полном объёме. Прошу приобщить к материалам дела расписку и выписку по банковскому счёту.'
'Суд уточняет, возражает ли истец против приобщения документов.'
'Я не возражаю, но прошу предоставить время для ознакомления с подлинником расписки.'
'Суд определил удовлетворить ходатайство. В судебном заседании объявляется перерыв.'
)
$voice=New-Object -ComObject SAPI.SpVoice
$ru=$voice.GetVoices('Language=419')
if (!$ru.Count) {throw 'Russian SAPI voice not installed'}
$voice.Voice=$ru.Item(0)
$stream=New-Object -ComObject SAPI.SpFileStream
$stream.Format.Type=18
$partial=Join-Path $dir ('recording-'+[guid]::NewGuid().ToString('N')+'.tmp')
$stream.Open($partial,3,$false)
try {
    $voice.AudioOutputStream=$stream
    foreach($line in $lines) { [void]$voice.Speak($line,0) }
} finally { $stream.Close() }
if ((Get-Item -LiteralPath $partial).Length -lt 32000) { throw 'SAPI output is empty' }
Move-Item -LiteralPath $partial -Destination $target
$lines | Set-Content -LiteralPath $reference -Encoding utf8
Write-Output $voice.Voice.GetDescription()
Get-Item -LiteralPath $target,$reference | Select-Object Name,Length
