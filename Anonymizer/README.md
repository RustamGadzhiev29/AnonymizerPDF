# Анонимайзер PDF 0.1

Сборка Windows x64 с компилятором .NET Framework 4.8. Рабочие компоненты модели в %LOCALAPPDATA%\pii-local или рядом с приложением в runtime. Обмен между окном и обработчиком идёт через перенаправленные стандартные потоки. Модель загружается при первом поиске. Страницы визуализируются заново при сохранении, затем маски закрашиваются до сжатия JPEG.

Для локальной сборки расположите эти файлы в папке src, а файл Инструкция.txt в соседней папке outputs. Папка work\desktop также должна быть рядом с src. Для сборки установщика используется настроенная среда pii-local с Python 3.12, каталогом models\rubert, tessdata и pii-guard. Выполняйте из родительской папки в PowerShell.

~~~powershell
New-Item -ItemType Directory -Force -Path outputs, work\desktop | Out-Null
$python = Join-Path $env:LOCALAPPDATA 'pii-local\.venv\Scripts\python.exe'
& .\src\build.ps1
& $python -B -X utf8 .\src\runtime.py
& $python -B -X utf8 .\src\bundle.py --runtime
& .\src\setup.ps1
~~~

В исходном проекте вместо src используется Anonymizer. При повторной упаковке собирайте runtime в новой пустой папке. Не добавляйте частные документы, конфигурацию или кэши в неё. Отладочная сборка с параметром -Test применяется только в рабочем проекте с тестовыми файлами.
