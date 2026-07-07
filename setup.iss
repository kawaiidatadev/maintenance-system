[Setup]
AppId={{B5E8E3F2-6F2A-4D1B-8E3A-2F3B5C8D9E1A}}
AppName=Sistema de Gestión de Mantenimiento
AppVersion=1.1
AppPublisher=+IAs
AppPublisherURL=https://MaintenanceSystem.com
DefaultDirName={autopf}\MaintenanceSystem
DefaultGroupName=Sistema de Mantenimiento
UninstallDisplayIcon={app}\logo.ico
Compression=lzma2
SolidCompression=yes
OutputDir=installer\Output
OutputBaseFilename=MaintenanceSystem_Setup
SetupIconFile=logo.ico
PrivilegesRequired=admin
WizardStyle=modern
DisableWelcomePage=no
DisableFinishedPage=no
ShowLanguageDialog=no
LanguageDetectionMethod=uilanguage

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Files]
Source: "app\*"; DestDir: "{app}\app"; Flags: recursesubdirs createallsubdirs
Source: "docker-compose.yml"; DestDir: "{app}"
Source: "Dockerfile"; DestDir: "{app}"
Source: "docker-entrypoint.sh"; DestDir: "{app}"
Source: "requirements.txt"; DestDir: "{app}"
Source: "run.py"; DestDir: "{app}"
Source: "config.py"; DestDir: "{app}"
Source: "init_db.py"; DestDir: "{app}"
Source: "installer\install.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "installer\setuph.ps1"; DestDir: "{app}"; Flags: ignoreversion
; Source: "setup_db.py"; DestDir: "{app}"                ; <-- ELIMINADA (COMENTADA)
Source: "installer\open_browser.ps1"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\Sistema de Mantenimiento"; Filename: "{cmd}"; Parameters: "/c start http://localhost:5002"; WorkingDir: "{app}"; IconFilename: "{app}\logo.ico"
Name: "{group}\Desinstalar"; Filename: "{uninstallexe}"
Name: "{commondesktop}\Sistema de Mantenimiento"; Filename: "{cmd}"; Parameters: "/c start http://localhost:5002"; WorkingDir: "{app}"; IconFilename: "{app}\logo.ico"

[Run]
; Ejecutar install.ps1 pasando credenciales directamente
Filename: "powershell.exe"; Parameters: "-ExecutionPolicy Bypass -File ""{app}\install.ps1"" -InstallDir ""{app}"" -AdminUser ""{code:GetAdminUser}"" -AdminPass ""{code:GetAdminPass}"" -AdminEmail ""{code:GetAdminEmail}"""; Flags: waituntilterminated

; Abrir navegador al finalizar (usa el puerto por defecto 5002)
Filename: "powershell.exe"; Parameters: "-ExecutionPolicy Bypass -File ""{app}\open_browser.ps1"" -Url ""http://localhost:5002"""; Description: "Abrir el sistema en el navegador"; Flags: postinstall nowait skipifsilent runhidden

[UninstallRun]
Filename: "powershell.exe"; Parameters: "-ExecutionPolicy Bypass -File ""{app}\setuph.ps1"" -Uninstall"; Flags: runhidden

[Code]

var
  AdminPage: TInputQueryWizardPage;
  AdminUser: String;
  AdminPass: String;
  AdminEmail: String;
  ErrorCode: Integer;
  CredentialsFile: String;

function GetAdminUser(Param: String): String;
begin
  Result := AdminUser;
end;

function GetAdminPass(Param: String): String;
begin
  Result := AdminPass;
end;

function GetAdminEmail(Param: String): String;
begin
  Result := AdminEmail;
end;

procedure InitializeWizard;
begin
  { Página para configurar el administrador }
  AdminPage := CreateInputQueryPage(
    wpSelectDir,
    'Configuración del Administrador',
    'Introduce las credenciales del administrador del sistema',
    'Estas credenciales se usarán para acceder al sistema por primera vez.' + #13#10#13#10 +
    '⚠️ GUARDA ESTAS CREDENCIALES EN UN LUGAR SEGURO.'
  );

  AdminPage.Add('Usuario administrador:', False);
  AdminPage.Add('Contraseña:', True);
  AdminPage.Add('Correo electrónico (opcional):', False);

  AdminPage.Values[0] := 'admin';
  AdminPage.Values[1] := '';
  AdminPage.Values[2] := 'admin@sistema.com';
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;

  if CurPageID = AdminPage.ID then
  begin
    if Trim(AdminPage.Values[0]) = '' then
    begin
      MsgBox('Debe indicar un usuario.', mbError, MB_OK);
      Result := False;
      Exit;
    end;

    if Length(AdminPage.Values[1]) < 6 then
    begin
      MsgBox('La contraseña debe tener al menos 6 caracteres.', mbError, MB_OK);
      Result := False;
      Exit;
    end;

    if (Trim(AdminPage.Values[2]) <> '') and
       (Pos('@', AdminPage.Values[2]) = 0) then
    begin
      MsgBox('Correo electrónico inválido.', mbError, MB_OK);
      Result := False;
      Exit;
    end;

    AdminUser := AdminPage.Values[0];
    AdminPass := AdminPage.Values[1];
    AdminEmail := AdminPage.Values[2];
  end;
end;

function IsDockerAvailable(): Boolean;
var
  ResultCode: Integer;
begin
  Result := False;

  if Exec(
      'cmd.exe',
      '/c docker --version',
      '',
      SW_HIDE,
      ewWaitUntilTerminated,
      ResultCode) then
  begin
    Result := (ResultCode = 0);
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  CredentialsMessage: String;
begin
  { Antes de comenzar la instalación }
  if CurStep = ssInstall then
  begin
    if not IsDockerAvailable() then
    begin
      if MsgBox(
           'Docker Desktop no está instalado o no está en ejecución.' + #13#10#13#10 +
           '¿Deseas descargarlo ahora?',
           mbConfirmation,
           MB_YESNO) = IDYES then
      begin
        ShellExec(
          'open',
          'https://www.docker.com/products/docker-desktop/',
          '',
          '',
          SW_SHOWNORMAL,
          ewNoWait,
          ErrorCode);
      end;

      MsgBox(
        'Este sistema requiere Docker Desktop.' + #13#10 +
        'Instálalo y vuelve a ejecutar el instalador.',
        mbError,
        MB_OK);

      Abort;
    end;
  end;

  { Instalación terminada - Mostrar credenciales y URLs }
  if CurStep = ssDone then
  begin
    CredentialsMessage := 
      '✅ Instalación completada correctamente.' + #13#10#13#10 +
      '═════════════════════════════════════════' + #13#10 +
      '🔑 CREDENCIALES DE ACCESO' + #13#10 +
      '═════════════════════════════════════════' + #13#10 +
      '  Usuario    : ' + AdminUser + #13#10 +
      '  Contraseña : ' + AdminPass + #13#10 +
      '  Correo     : ' + AdminEmail + #13#10 +
      '═════════════════════════════════════════' + #13#10 +
      '  URLs de acceso:' + #13#10 +
      '  http://localhost:5000' + #13#10 +
      '  http://localhost:5002' + #13#10 +
      '  http://localhost:8080' + #13#10 +
      '  (Prueba con cualquiera)' + #13#10 +
      '═════════════════════════════════════════' + #13#10#13#10 +
      '⚠️ GUARDA ESTAS CREDENCIALES EN UN LUGAR SEGURO.' + #13#10 +
      '📁 También se han guardado en: {app}\credenciales.txt';

    // Mostrar mensaje con credenciales
    MsgBox(CredentialsMessage, mbInformation, MB_OK);

    // Crear archivo de credenciales en la carpeta de instalación
    CredentialsFile := ExpandConstant('{app}\credenciales.txt');
    if SaveStringToFile(CredentialsFile, 
      '═════════════════════════════════════════' + #13#10 +
      'SISTEMA DE GESTIÓN DE MANTENIMIENTO' + #13#10 +
      '═════════════════════════════════════════' + #13#10 +
      'CREDENCIALES DE ACCESO' + #13#10 +
      '═════════════════════════════════════════' + #13#10 +
      '  Usuario    : ' + AdminUser + #13#10 +
      '  Contraseña : ' + AdminPass + #13#10 +
      '  Correo     : ' + AdminEmail + #13#10 +
      '═════════════════════════════════════════' + #13#10 +
      '  URLs de acceso:' + #13#10 +
      '  http://localhost:5000' + #13#10 +
      '  http://localhost:5002' + #13#10 +
      '  http://localhost:8080' + #13#10 +
      '  (Prueba con cualquiera)' + #13#10 +
      '═════════════════════════════════════════' + #13#10#13#10 +
      '⚠️ GUARDA ESTAS CREDENCIALES EN UN LUGAR SEGURO.' + #13#10#13#10 +
      'Fecha de instalación: ' + GetDateTimeString('dd/mm/yyyy hh:nn:ss', '-', ':'),
      True) then
    begin
      // Archivo creado exitosamente
    end;
  end;
end;