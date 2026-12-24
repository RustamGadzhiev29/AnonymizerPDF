[CmdletBinding()]
param([string]$Compiler, [string]$DocsPython)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
if (!$Compiler) { $Compiler = Join-Path $root 'work\desktop\compiler\inno\ISCC.exe' }
if (!$DocsPython) { $DocsPython = (Get-Command python.exe -CommandType Application).Source }
$Compiler = (Resolve-Path -LiteralPath $Compiler).Path
$py = Join-Path $env:LOCALAPPDATA 'pii-local\.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $py)) { throw 'Нужен Python 3.12 в pii-local.' }
$stage = Join-Path $root ('work\desktop\pkg-' + [guid]::NewGuid().ToString('N').Substring(0,8))
$payload = Join-Path $stage 'payload'
$out = Join-Path $stage 'dist'
$src = Join-Path $payload 'src'
New-Item -ItemType Directory -Path $out, "$src\Anonymizer", "$src\outputs" | Out-Null
Write-Host "Сборка в $stage"
& (Join-Path $root 'build.ps1') -Configuration Release -Rebuild
if ($LASTEXITCODE) { throw 'Ошибка сборки Release.' }
$app = Get-Item (Join-Path $PSScriptRoot 'bin\x64\Release\AnonymizerPDF.exe')
$version = $app.VersionInfo.ProductVersion
if ($version -notmatch '^\d+\.\d+\.\d+(-[a-z0-9.]+)?$') { throw 'Проверьте версию приложения.' }
$destination = Join-Path $root "outputs\v$version"
if (Test-Path -LiteralPath $destination) { throw "Папка уже существует. Сохраните прежнюю сборку отдельно перед повторной упаковкой. $destination" }
Copy-Item -LiteralPath $app.FullName -Destination $payload
Copy-Item -LiteralPath "$root\outputs\Инструкция.txt" -Destination $payload
Copy-Item -LiteralPath "$root\outputs\Инструкция.txt" -Destination "$src\outputs"
Copy-Item -LiteralPath "$root\CHANGELOG.md" -Destination $payload
Copy-Item -LiteralPath "$root\CHANGELOG.md" -Destination $out
foreach ($file in 'build.ps1','AnonymizerPDF.sln','README.md','CHANGELOG.md') {
    Copy-Item -LiteralPath "$root\$file" -Destination $src
}
foreach ($file in 'AnonymizerPDF.csproj','App.ico','Main.xaml','Desktop.cs','Audio.cs','TextFiles.cs','Speakers.cs','CopyReview.cs','Review.cs','LocalEngine.cs',
                  'core.py','worker.py','build.ps1','Setup.iss','setup.ps1','runtime.py','guide.py','README.md') {
    Copy-Item -LiteralPath "$PSScriptRoot\$file" -Destination "$src\Anonymizer"
}
New-Item -ItemType Directory -Path "$src\Anonymizer\audio" | Out-Null
foreach ($file in 'speech.py','speakers.py','desktop_speech.py','redaction.py','Install.ps1','install_models.py','requirements.lock','models.lock.json','README.md') {
    Copy-Item -LiteralPath "$PSScriptRoot\audio\$file" -Destination "$src\Anonymizer\audio"
}
& $DocsPython -B -X utf8 "$PSScriptRoot\guide.py" $version "$out\AnonymizerPDF-Guide-RU.pdf"
if ($LASTEXITCODE) { throw 'Ошибка создания инструкции. Для неё требуется ReportLab.' }
Copy-Item -LiteralPath "$out\AnonymizerPDF-Guide-RU.pdf" -Destination $payload
& $py -B -X utf8 "$PSScriptRoot\runtime.py" $payload
if ($LASTEXITCODE) { throw 'Ошибка подготовки компонентов.' }
$license = Get-Item "$payload\runtime\python\Lib\site-packages\pymupdf-*.dist-info\licenses\GNU_AFFERO_GPL_3.0.txt"
Copy-Item -LiteralPath $license.FullName -Destination "$payload\COPYING.txt"
& $Compiler /Q "/DPayload=$payload" "/O$out" "$PSScriptRoot\Setup.iss"
if ($LASTEXITCODE) { throw 'Ошибка компиляции установщика.' }
$setup = Get-Item -LiteralPath "$out\AnonymizerPDF-Setup-$version.exe"
# Inno Setup pads version strings with spaces in Windows version resources.
if ($setup.VersionInfo.FileVersion.Trim() -ne $app.VersionInfo.FileVersion.Trim() -or
    $setup.VersionInfo.ProductVersion.Trim() -ne $version) {
    throw 'Версии программы и установщика различаются.'
}
Get-ChildItem -LiteralPath $out -File | Sort-Object Name | ForEach-Object {
    '{0}  {1}' -f (Get-FileHash -Algorithm SHA256 -LiteralPath $_.FullName).Hash, $_.Name
} | Set-Content -LiteralPath "$out\SHA256.txt" -Encoding utf8
[IO.Directory]::Move($out,$destination)
Write-Host "Готово — $destination"
