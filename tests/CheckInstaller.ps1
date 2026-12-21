[CmdletBinding()]
param([Parameter(Mandatory)][string]$Installer)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$setup = Get-Item -LiteralPath $Installer
$dist = $setup.DirectoryName
$version = (Get-Item -LiteralPath "$root\Anonymizer\bin\x64\Release\AnonymizerPDF.exe").VersionInfo.ProductVersion
if ($version -notmatch '^\d+\.\d+\.\d+(-[a-z0-9.]+)?$' -or
    $dist -ne (Join-Path $root "outputs\v$version") -or $setup.Name -ne "AnonymizerPDF-Setup-$version.exe") {
    throw 'Expected local beta release build.'
}
$manifest = Get-Content -LiteralPath "$dist\SHA256.txt" -Encoding UTF8
foreach ($file in $setup.Name,'Инструкция.pdf','CHANGELOG.md') {
    $hash = (Get-FileHash -LiteralPath "$dist\$file").Hash
    if ($manifest -notcontains "$hash  $file") { throw "Checksum mismatch for $file" }
}
$entry = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\AnonymizerPDF.Windows.x64_is1'
if ((Test-Path -LiteralPath $entry) -or (Test-Path -LiteralPath "$env:LOCALAPPDATA\Programs\AnonymizerPDF")) {
    throw 'An installation already exists. Run on a separate test profile.'
}
$test = (New-Item -ItemType Directory -Path (Join-Path $root ('work\desktop\setup-' + [guid]::NewGuid().ToString('N').Substring(0,8)))).FullName
$app = Join-Path $test 'Проверка установки'
$exe = Join-Path $app 'AnonymizerPDF.exe'
$py = Join-Path $app 'runtime\python\python.exe'
Write-Host "Working directory $test"
$net = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
& "$net\csc.exe" /nologo /target:exe /platform:x64 /codepage:65001 "/out:$test\CheckBuild.exe" "/r:$net\WPF\WindowsBase.dll" "/r:$net\WPF\PresentationCore.dll" "/r:$net\WPF\PresentationFramework.dll" /r:System.Xaml.dll "$PSScriptRoot\CheckBuild.cs"
if ($LASTEXITCODE) {throw 'Could not compile desktop test'}
function Invoke-PackageTest([string]$Program,[string]$Step,[string]$Options) {
    $flags = "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /LOG=""$test\$Step.log"" $Options"
    $proc = Start-Process -FilePath $Program -ArgumentList $flags -Wait -PassThru -WindowStyle Hidden
    if ($proc.ExitCode -ne 0) { throw "Failed $Step ($($proc.ExitCode)). See $test\$Step.log" }
    Write-Host "Passed $Step"
}
$flags = "/NOICONS /TASKS="""" /DIR=""$app"""
try {
    Invoke-PackageTest $setup.FullName 'install' $flags
    $props = Get-ItemProperty -LiteralPath $entry
    if ($props.InstallLocation.TrimEnd('\') -ne $app -or $props.DisplayVersion -ne $version) {
        throw 'Unexpected uninstall registration'
    }
    foreach ($file in 'src\Anonymizer\Review.cs','COPYING.txt','packages.txt','runtime\models\rubert\model.safetensors','runtime\tessdata\rus.traineddata') {
        if (!(Test-Path -LiteralPath "$app\$file")) {throw "Not installed $file"}
    }
    $sample = Join-Path $test 'check_names_and_passport.py'
    Copy-Item -LiteralPath "$root\work\check_names_and_passport.py" -Destination $sample
    & $py -I -B -X utf8 $sample create
    if ($LASTEXITCODE) {throw 'Could not create fixture'}
    # Four pages exercise the parallel OCR/export code path on eligible PCs.
    $repeat = @'
import sys, pymupdf as pdf
from pathlib import Path
path = Path(sys.argv[1])/'names_passport_scan.pdf'
data = path.read_bytes()
with pdf.open() as book:
    for _ in range(4):
        with pdf.open(stream=data, filetype='pdf') as page:
            book.insert_pdf(page)
    book.save(path)
'@
    & $py -I -B -X utf8 -c $repeat $test
    if ($LASTEXITCODE) {throw 'Could not assemble the four-page scan'}
    $sentinel = Join-Path $app 'keep-me.txt'
    Set-Content -LiteralPath $sentinel -Value 'preserve'
    $doc = Join-Path $app 'Инструкция.txt'
    $expected = (Get-FileHash -LiteralPath $doc).Hash
    Set-Content -LiteralPath $doc -Value 'test repair'
    Invoke-PackageTest $setup.FullName 'reinstall' $flags
    if ((Get-FileHash -LiteralPath $doc).Hash -ne $expected) { throw 'Repair failed' }
    if ((Get-FileHash -LiteralPath $exe).Hash -ne (Get-FileHash -LiteralPath "$root\Anonymizer\bin\x64\Release\AnonymizerPDF.exe").Hash) {
        throw 'Packaged EXE differs from Release'
    }
    & "$test\CheckBuild.exe" $exe $test Release
    if ($LASTEXITCODE) { throw 'Installed application failed' }
    $split = @'
import sys, pymupdf as pdf
from pathlib import Path
folder = Path(sys.argv[1])
with pdf.open(folder/'result.pdf') as book:
    assert len(book) == 4
    for n in range(4):
        with pdf.open() as page:
            page.insert_pdf(book, from_page=n, to_page=n)
            page.save(folder/f'page-{n}.pdf')
'@
    & $py -I -B -X utf8 -c $split $test
    if ($LASTEXITCODE) {throw 'Incorrect output page count'}
    foreach ($n in 0..3) {
        & $py -I -B -X utf8 $sample check "page-$n.pdf"
        if ($LASTEXITCODE) { throw "Export check failed on page $n" }
    }
} finally {
    $uninstaller = Join-Path $app 'unins000.exe'
    if ((Test-Path -LiteralPath $uninstaller) -and (Test-Path -LiteralPath $entry) -and
        (Get-ItemProperty -LiteralPath $entry).InstallLocation.TrimEnd('\') -eq $app) {
        Invoke-PackageTest $uninstaller 'uninstall' ''
    }
}
if ((Test-Path -LiteralPath $entry) -or (Test-Path -LiteralPath $exe) -or (Test-Path -LiteralPath "$app\runtime") -or
    (Get-Content -LiteralPath $sentinel) -ne 'preserve') {throw 'Unexpected uninstall result'}
Write-Host 'Passed checksums, registration, repair, offline engine, uninstall and preservation of unrelated files.'
