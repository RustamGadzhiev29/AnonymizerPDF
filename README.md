# Анонимайзер PDF

Локальное приложение для Windows x64. Интерфейс написан на C# и WPF для .NET Framework 4.8. Распознавание текста, поиск персональных данных и формирование обезличенной копии выполняет отдельный процесс Python на этом же компьютере.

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
| Anonymizer/LocalEngine.cs | Запуск Python и обмен JSON через стандартные потоки |
| Anonymizer/core.py | Координаты масок, поиск имён, ориентация скана |
| Anonymizer/worker.py | Обработка команд, распознавание, запись PDF |
| Anonymizer/Setup.iss | Установщик для Windows и регистрация удаления |

Main.xaml загружается через XamlReader. Разметка, core.py и worker.py встроены в EXE под исходными именами. После изменения любого из них пересоберите приложение. Обработчик в памяти объединяет оба файла Python в одну программу.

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

Параметр **-Test** использует подготовленную среду pii-local, создаёт скан с вымышленными данными и загружает именно собранный EXE. Тест проверяет окно, поиск и сохранение, затем сверяет маски по пикселям и проверяет отсутствие извлекаемого текста. Каждый запуск пишет результаты в новую папку **work\desktop\test-…**. Файл names_passport_scan.pdf из неё подходит для проверки с F5.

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
