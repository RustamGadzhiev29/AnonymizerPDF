#define ExeName "AnonymizerPDF.exe"
#define AppName "Анонимайзер PDF"
#define AppVersion GetStringFileInfo(Payload + "\" + ExeName, "ProductVersion")
#define NumericVersion GetFileVersion(Payload + "\" + ExeName)
#if AppVersion == ""
  #error Missing product version
#endif

[Setup]
AppId=AnonymizerPDF.Windows.x64
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
VersionInfoVersion={#NumericVersion}
VersionInfoProductVersion={#NumericVersion}
VersionInfoProductTextVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\AnonymizerPDF
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
WizardStyle=modern
SetupIconFile=App.ico
UninstallDisplayIcon={app}\{#ExeName}
OutputBaseFilename=AnonymizerPDF-Setup-{#AppVersion}
Compression=zip
SolidCompression=no
CloseApplications=no
RestartApplications=no
AllowUNCPath=no
AllowNetworkDrive=no
AlwaysShowDirOnReadyPage=yes
DisableWelcomePage=no
ShowLanguageDialog=no

[Languages]
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"

[Messages]
WelcomeLabel2=Программа обрабатывает PDF, изображения и текст на этом компьютере. Распознавание сканов и поиск персональных данных входят в комплект. Для расшифровки аудио установите речевые модели отдельно по инструкции.%n%nПеред обновлением закройте приложение.%n%nЭто бета-версия. Проверьте результат перед передачей копии.

[Tasks]
Name: "desktopicon"; Description: "Создать ярлык на рабочем столе"; Flags: unchecked

[Files]
Source: "{#Payload}\{#ExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Payload}\packages.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Payload}\runtime\*"; DestDir: "{app}\runtime"; Flags: ignoreversion recursesubdirs
Source: "{#Payload}\COPYING.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Payload}\src\*"; DestDir: "{app}\src"; Flags: ignoreversion recursesubdirs
Source: "{#Payload}\Инструкция.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Payload}\AnonymizerPDF-Guide-RU.pdf"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Payload}\CHANGELOG.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#ExeName}"
Name: "{group}\Инструкция"; Filename: "{app}\Инструкция.txt"
Name: "{userdesktop}\{#AppName} (бета)"; Filename: "{app}\{#ExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#ExeName}"; Description: "Запустить программу"; Flags: postinstall nowait skipifsilent unchecked

[Code]
function InitializeSetup(): Boolean;
var
  Release, Installed: Cardinal;
begin
  Result := False;
  if not RegQueryDWordValue(HKLM64, 'SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full', 'Release', Release)
     or (Release < 528040) then begin
    SuppressibleMsgBox('Установите Microsoft .NET Framework 4.8 или новее и повторите установку.', mbError, MB_OK, IDOK);
    Exit;
  end;
  if not RegQueryDWordValue(HKLM64, 'SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64', 'Installed', Installed)
     or (Installed <> 1) then begin
    SuppressibleMsgBox('Требуется Microsoft Visual C++ Redistributable 2015–2022 (x64). Установите его и запустите установщик снова.', mbError, MB_OK, IDOK);
    Exit;
  end;
  Result := True;
end;

function HasContents(Folder: String): Boolean;
var
  Item: TFindRec;
begin
  Result := False;
  if FindFirst(AddBackslash(Folder) + '*', Item) then begin
    try
      repeat
        if (Item.Name <> '.') and (Item.Name <> '..') then begin
          Result := True;
          Exit;
        end;
      until not FindNext(Item);
    finally
      FindClose(Item);
    end;
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Folder, Exe: String;
  Current, Target: Int64;
begin
  Result := '';
  Folder := ExpandConstant('{app}');
  Exe := AddBackslash(Folder) + '{#ExeName}';
  if DirExists(Folder) and HasContents(Folder) then begin
    if not FileExists(Exe) or not FileExists(AddBackslash(Folder) + 'packages.txt') or
       not FileExists(AddBackslash(Folder) + 'unins000.exe') then begin
      Result := 'Выберите пустую папку или папку установленной бета-версии.';
      Exit;
    end;
    if not GetPackedVersion(Exe, Current) or not StrToVersion('{#NumericVersion}', Target) then begin
      Result := 'Не удалось проверить версию приложения.';
      Exit;
    end;
    if ComparePackedVersion(Current, Target) > 0 then begin
      Result := 'Уже установлена более новая версия программы.';
      Exit;
    end;
    if CheckForMutexes('AnonymizerPDF.Running.x64') then
      Result := 'Закройте Анонимайзер PDF и повторите установку.';
  end;
end;

function InitializeUninstall(): Boolean;
begin
  Result := not CheckForMutexes('AnonymizerPDF.Running.x64');
  if not Result then
    SuppressibleMsgBox('Перед удалением закройте Анонимайзер PDF.', mbError, MB_OK, IDOK);
end;
