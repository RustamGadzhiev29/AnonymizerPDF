# Анонимайзер PDF

Локальное приложение для Windows x64. Поддерживает PDF, изображения, текстовые файлы, DOCX и расшифровки MP3 и WAV. [Как открыть файл, проверить маски и сохранить копию](Anonymizer/README.md).

В [выпуске 0.3.0-beta](https://github.com/RustamGadzhiev29/AnonymizerPDF/releases/tag/v0.3.0-beta) скачайте **AnonymizerPDF-Setup-0.3.0-beta.exe**. Для обработки документов всё необходимое входит в комплект. Для MP3 и WAV дополнительно [установите аудиомодуль](Anonymizer/audio/README.md).

Интерфейс написан на C# и WPF для .NET Framework 4.8. Распознавание текста, поиск персональных данных и формирование графических копий выполняет отдельный процесс Python на этом же компьютере.

## Отладка в Visual Studio

1. Для работы в IDE нужны Visual Studio с компонентами разработки классических приложений .NET, .NET Framework 4.8 SDK и Targeting Pack 4.8.
2. Откройте **AnonymizerPDF.sln** в корне репозитория. Выберите **Debug | x64**. Запускаемый проект один — **AnonymizerPDF**.
3. В файле **Anonymizer/Desktop.cs** поставьте точку останова клавишей F9 на первой исполняемой строке метода **Scan()**.
4. Нажмите F5, откройте тестовый PDF и выберите «Найти данные». Проверьте выбранные категории и массив страниц. Нажмите F10 для следующего шага или F5 для продолжения.
5. Для отладки сохранения поставьте точку останова внутри **Save()**. Для просмотра обмена командами с Python откройте **LocalEngine.Ask()**. Не копируйте содержимое реальных документов из отладчика в отчёты.

В Debug выключена оптимизация и создаётся PDB. F5 запускает отладку C#. Python выполняется в отдельном процессе. Для него нужен отдельный отладчик, если требуется пошаговое выполнение.

## Где менять код

| Файл | Задача |
|---|---|
| Anonymizer/Main.xaml | Разметка окна и стили |
| Anonymizer/Desktop.cs | Запуск, кнопки, просмотр и редактирование масок |
| Anonymizer/TextFiles.cs | Загрузка TXT, MD, LOG и основного текста DOCX |
| Anonymizer/LocalEngine.cs | Запуск Python и обмен JSON через стандартные потоки |
| Anonymizer/Audio.cs, Anonymizer/audio/desktop_speech.py | Выбор модели, распознавание Whisper Large-v3 Turbo по умолчанию и быстрый режим GigaAM-v4 |
| Anonymizer/Speakers.cs, Anonymizer/audio/speakers.py | Группировка реплик по голосам, прослушивание и назначение ролей |
| Anonymizer/core.py | Координаты масок, поиск имён, ориентация скана |
| Anonymizer/audio/redaction.py | Даты рождения, составные адреса и повторные ФИО в расшифровках |
| Anonymizer/CopyReview.cs | Подсказки spaCy в копии, переход к реплике и ручная проверка |
| Anonymizer/worker.py | Обработка команд, распознавание, импорт изображений, запись PDF и графических копий |
| Anonymizer/Setup.iss | Установщик для Windows и регистрация удаления |

Main.xaml загружается через XamlReader. Разметка и обработчики Python встроены в EXE. После их изменения пересоберите приложение. Для поиска данных LocalEngine объединяет core.py, audio/redaction.py и worker.py в памяти. Для аудио объединяются speech.py, speakers.py и desktop_speech.py из папки audio. Новые модели разделения голосов устанавливаются через [установщик аудиомодуля](Anonymizer/audio/README.md).

## Сборка без IDE

Из корня репозитория в PowerShell 7 выполните одну из команд.

~~~powershell
.\build.ps1
.\build.ps1 -Configuration Release -Rebuild
.\build.ps1 -Configuration Debug -Test
~~~

Если выполнение PS1 запрещено, сборку можно вызвать напрямую в Windows PowerShell. Изменять политику запуска сценариев не нужно.

~~~powershell
$vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
$msbuild = & $vswhere -latest -products '*' -requires Microsoft.Component.MSBuild -find 'MSBuild\**\Bin\MSBuild.exe' | Select-Object -First 1
& $msbuild .\AnonymizerPDF.sln /t:Build /p:Configuration=Debug /p:Platform=x64
.\Anonymizer\bin\x64\Debug\AnonymizerPDF.exe
~~~

Для командной строки с Build Tools без Targeting Pack предусмотрена сборка с локальными системными библиотеками .NET Framework x64. В этом режиме доступны библиотеки именно этого ПК. Для проверки совместимости с целевой версией 4.8 используйте её Targeting Pack.

Debug и Release сохраняются раздельно в **Anonymizer\bin\x64**. Папка **outputs** при этом не меняется. Для упаковки дистрибутива своей версии используйте [отдельную инструкцию](Anonymizer/README.md). Скрипт Anonymizer\build.ps1 собирает EXE в outputs для этого процесса.

## Проверка на тестовом скане

Компиляция C# не требует модели. Для поиска данных приложение использует runtime рядом с EXE или локальную среду %LOCALAPPDATA%\pii-local с .venv\Scripts\python.exe, models\rubert и tessdata с русским и английским языками. Модель и зависимости Python в Git не входят.

Для изображений в этой среде нужен Pillow с поддержкой JPEG, WebP и TIFF. Для подготовки окружения разработчика в PowerShell выполните

~~~powershell
& "$env:LOCALAPPDATA\pii-local\.venv\Scripts\python.exe" -I -m pip install --only-binary=:all: Pillow==13.0.0
~~~

Параметр **-Test** использует подготовленную среду pii-local и загружает собранный EXE. Тест создаёт PDF, JPG, TXT, MD, LOG и DOCX с вымышленными данными, проверяет окно, поиск и сохранение. Он сверяет маски по пикселям, отсутствие текстового слоя в PDF, состав нового DOCX и сохранность исходников. Каждый запуск пишет результаты в новую папку **work\desktop\test-…**. Файлы names_passport_scan.pdf, scan.jpg и input.docx из неё подходят для проверки с F5.

## Локальный Git

Рабочая ветка — **main**. Перед коммитом проверьте список файлов и изменения.

~~~powershell
git status --short
git diff
git add -- Anonymizer/Desktop.cs
git diff --cached
git commit -m "Уточнить обработку кнопки поиска"
~~~

Замените путь и сообщение на свои. Храните рабочие документы вне репозитория. В outputs отслеживаются только инструкция и исходный скрипт, а в work только перечисленные в .gitignore тестовые программы.
