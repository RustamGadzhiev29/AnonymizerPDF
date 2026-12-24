[CmdletBinding()]
param(
    [ValidateSet('Debug', 'Release')]
    [string]$Configuration = 'Debug',
    [switch]$Rebuild,
    [switch]$Test
)

$ErrorActionPreference = 'Stop'
$msbuild = (Get-Command MSBuild.exe -CommandType Application -ErrorAction SilentlyContinue |
    Select-Object -First 1).Source
if (-not $msbuild) {
    $finder = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
    if (Test-Path -LiteralPath $finder) {
        $msbuild = & $finder -latest -products '*' -requires Microsoft.Component.MSBuild -find 'MSBuild\**\Bin\MSBuild.exe' |
            Select-Object -First 1
    }
}
if (-not $msbuild) { throw 'MSBuild не найден. Нужны Visual Studio или Build Tools с компонентами .NET для Windows.' }

$solution = Join-Path $PSScriptRoot 'AnonymizerPDF.sln'
$target = if ($Rebuild) { 'Rebuild' } else { 'Build' }
& $msbuild $solution /nologo "/t:$target" "/p:Configuration=$Configuration" /p:Platform=x64 /nodeReuse:false /p:UseSharedCompilation=false /verbosity:minimal
if ($LASTEXITCODE -ne 0) { throw "Ошибка сборки MSBuild ($LASTEXITCODE)." }

if ($Test) {
    $exe = Join-Path $PSScriptRoot "Anonymizer\bin\x64\$Configuration\AnonymizerPDF.exe"
    $py = Join-Path $env:LOCALAPPDATA 'pii-local\.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $py)) { throw 'Для теста нужна локальная среда pii-local.' }
    $out = Join-Path $PSScriptRoot ('work\desktop\test-' + [Guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $out | Out-Null
    $check = Join-Path $out 'check_names_and_passport.py'
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'work\check_names_and_passport.py') -Destination $check
    & $py -I -B -X utf8 $check create
    if ($LASTEXITCODE -ne 0) { throw 'Ошибка подготовки тестового скана.' }
    $formats = Join-Path $PSScriptRoot 'tests\format_checks.py'
    & $py -I -B -X utf8 $formats create $out
    if ($LASTEXITCODE -ne 0) { throw 'Ошибка подготовки изображения и текста.' }

    $net = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
    $runner = Join-Path $out 'CheckBuild.exe'
    & "$net\csc.exe" /nologo /target:exe /platform:x64 /codepage:65001 "/out:$runner" "/r:$net\WPF\WindowsBase.dll" "/r:$net\WPF\PresentationCore.dll" "/r:$net\WPF\PresentationFramework.dll" /r:System.Xaml.dll (Join-Path $PSScriptRoot 'tests\CheckBuild.cs')
    if ($LASTEXITCODE -ne 0) { throw 'Ошибка сборки теста.' }
    & $runner $exe $out $Configuration
    if ($LASTEXITCODE -ne 0) { throw 'Ошибка проверки приложения.' }
    & $py -I -B -X utf8 $check check result.pdf
    if ($LASTEXITCODE -ne 0) { throw 'Ошибка проверки масок.' }
    & $py -I -B -X utf8 $formats check $out
    if ($LASTEXITCODE -ne 0) { throw 'Ошибка проверки изображений и текста.' }
    Write-Output "Проверка пройдена. Тестовые файлы — $out"
}
