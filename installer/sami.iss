; ============================================================================
;  SAMI · Sistema de Asistencia al Mantenimiento Industrial
;  Instalador Windows (Inno Setup 6). Compilar con build_installer.ps1
;
;  Modos:
;   - Servidor: instala SAMI.exe (sin Python ni Docker), BD SQLite en
;     %ProgramData%\SAMI, tarea de arranque "SAMI Servidor" (cuenta SYSTEM)
;     y configuración de LDAP / Active Directory.
;   - Cliente:  sólo accesos directos al servidor de la red.
; ============================================================================
#define AppName "SAMI - Mantenimiento"
#ifndef AppVersion
  #define AppVersion "2.0.0"
#endif
#define TaskName "SAMI Servidor"

[Setup]
AppId={{6F1C2A7E-3B5D-4E8A-9C1F-5A7B2D4E6F80}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=SAMI
DefaultDirName={autopf}\SAMI
DefaultGroupName=SAMI Mantenimiento
UninstallDisplayIcon={app}\logo.ico
SetupIconFile=..\logo.ico
OutputDir=..\_build\installer
OutputBaseFilename=SAMI_Setup_{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern
DisableProgramGroupPage=yes
ShowLanguageDialog=no
CloseApplications=force

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Types]
Name: "server"; Description: "Servidor: este equipo aloja SAMI y la base de datos"
Name: "client"; Description: "Cliente: acceso directo a un servidor SAMI de la red"

[Components]
Name: "server"; Description: "Servidor SAMI"; Types: server; Flags: exclusive
Name: "client"; Description: "Acceso de cliente"; Types: client; Flags: exclusive

[Tasks]
Name: "firewall"; Description: "Permitir el acceso desde otras computadoras de la red (regla de firewall)"; Components: server
Name: "desktopicon"; Description: "Crear acceso directo en el escritorio"

[Dirs]
Name: "{commonappdata}\SAMI"; Permissions: users-modify; Components: server
Name: "{commonappdata}\SAMI\uploads"; Permissions: users-modify; Components: server
Name: "{commonappdata}\SAMI\logs"; Permissions: users-modify; Components: server

[Files]
Source: "..\_build\dist\SAMI\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Components: server
Source: "..\logo.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\docs\MANUAL_INSTALACION.md"; DestDir: "{app}\docs"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\SAMI Mantenimiento"; Filename: "{app}\SAMI.exe"; Parameters: "--open"; IconFilename: "{app}\logo.ico"; Components: server
Name: "{autodesktop}\SAMI Mantenimiento"; Filename: "{app}\SAMI.exe"; Parameters: "--open"; IconFilename: "{app}\logo.ico"; Tasks: desktopicon; Components: server
Name: "{autoprograms}\SAMI - Carpeta de datos"; Filename: "{commonappdata}\SAMI"; Components: server
Name: "{autoprograms}\Desinstalar SAMI"; Filename: "{uninstallexe}"

[INI]
Filename: "{autoprograms}\SAMI Mantenimiento.url"; Section: "InternetShortcut"; Key: "URL"; String: "{code:GetServerUrl}"; Components: client
Filename: "{autoprograms}\SAMI Mantenimiento.url"; Section: "InternetShortcut"; Key: "IconFile"; String: "{app}\logo.ico"; Components: client
Filename: "{autoprograms}\SAMI Mantenimiento.url"; Section: "InternetShortcut"; Key: "IconIndex"; String: "0"; Components: client
Filename: "{autodesktop}\SAMI Mantenimiento.url"; Section: "InternetShortcut"; Key: "URL"; String: "{code:GetServerUrl}"; Components: client; Tasks: desktopicon
Filename: "{autodesktop}\SAMI Mantenimiento.url"; Section: "InternetShortcut"; Key: "IconFile"; String: "{app}\logo.ico"; Components: client; Tasks: desktopicon
Filename: "{autodesktop}\SAMI Mantenimiento.url"; Section: "InternetShortcut"; Key: "IconIndex"; String: "0"; Components: client; Tasks: desktopicon

[Run]
Filename: "{app}\SAMI.exe"; Parameters: "--open"; Description: "Abrir SAMI en el navegador"; Flags: postinstall nowait skipifsilent; Components: server
Filename: "{code:GetServerUrl}"; Description: "Abrir SAMI en el navegador"; Flags: postinstall nowait skipifsilent shellexec; Components: client

[UninstallRun]
Filename: "{sys}\schtasks.exe"; Parameters: "/End /TN ""{#TaskName}"""; Flags: runhidden; RunOnceId: "EndTask"
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM SAMI.exe"; Flags: runhidden; RunOnceId: "KillSami"
Filename: "{sys}\schtasks.exe"; Parameters: "/Delete /F /TN ""{#TaskName}"""; Flags: runhidden; RunOnceId: "DelTask"
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""SAMI Mantenimiento"""; Flags: runhidden; RunOnceId: "DelFw"

[Code]
var
  AdminPage: TInputQueryWizardPage;
  NetPage: TInputQueryWizardPage;
  LdapOptPage: TInputOptionWizardPage;
  LdapPage: TInputQueryWizardPage;
  ClientPage: TInputQueryWizardPage;
  ExistingConfig: Boolean;

function DataDir(): String;
begin
  Result := ExpandConstant('{commonappdata}\SAMI');
end;

function EnvFile(): String;
begin
  Result := DataDir() + '\sami.env';
end;

function IsServer(): Boolean;
begin
  Result := WizardIsComponentSelected('server');
end;

function GetServerUrl(Param: String): String;
begin
  Result := Trim(ClientPage.Values[0]);
  if Result = '' then
    Result := 'http://localhost:5000';
end;

function RandomHex(Len: Integer): String;
var
  I: Integer;
begin
  Result := '';
  for I := 1 to Len do
    Result := Result + Copy('0123456789abcdef', Random(16) + 1, 1);
end;

procedure InitializeWizard;
begin
  ExistingConfig := FileExists(EnvFile());

  AdminPage := CreateInputQueryPage(wpSelectComponents,
    'Administrador local de respaldo',
    'Cuenta para entrar aunque el dominio no responda',
    'Los usuarios entrarán con su cuenta de red (LDAP). Esta cuenta local sirve para la primera ' +
    'configuración y como respaldo. Guárdala en un lugar seguro.');
  AdminPage.Add('Usuario:', False);
  AdminPage.Add('Contraseña (mínimo 8 caracteres):', True);
  AdminPage.Add('Confirmar contraseña:', True);
  AdminPage.Add('Correo (opcional):', False);
  AdminPage.Values[0] := 'admin';

  NetPage := CreateInputQueryPage(AdminPage.ID,
    'Red', 'Puerto del servidor web',
    'Las demás computadoras abrirán http://<nombre-o-IP-de-este-equipo>:<puerto>');
  NetPage.Add('Puerto:', False);
  NetPage.Values[0] := '5000';

  LdapOptPage := CreateInputOptionPage(NetPage.ID,
    'Inicio de sesión', 'Autenticación con el directorio de la empresa',
    'Se recomienda usar LDAP / Active Directory: cada persona entra con su usuario y contraseña de Windows.',
    False, False);
  LdapOptPage.Add('Usar LDAP / Active Directory de la empresa');
  LdapOptPage.Values[0] := True;

  LdapPage := CreateInputQueryPage(LdapOptPage.ID,
    'LDAP / Active Directory', 'Datos del dominio (detectados para IDEAR)',
    'Los grupos de AD definen el rol en SAMI. Si un grupo no existe, déjalo vacío: ' +
    'esos usuarios entrarán con el rol "técnico".');
  LdapPage.Add('Servidor(es) LDAP (separados por coma):', False);
  LdapPage.Add('Base DN:', False);
  LdapPage.Add('Sufijo UPN (usuario@sufijo):', False);
  LdapPage.Add('Dominio NetBIOS:', False);
  LdapPage.Add('Grupo AD para rol Administrador:', False);
  LdapPage.Add('Grupo AD para rol Supervisor:', False);
  LdapPage.Add('Grupo AD autorizado para entrar (vacío = todo el dominio):', False);
  LdapPage.Values[0] := 'ldap://Stardust.Idear.local';
  LdapPage.Values[1] := 'DC=Idear,DC=local';
  LdapPage.Values[2] := 'idear.local';
  LdapPage.Values[3] := 'IDEAR';
  LdapPage.Values[4] := 'SAMI-Admins';
  LdapPage.Values[5] := 'SAMI-Supervisores';
  LdapPage.Values[6] := '';

  ClientPage := CreateInputQueryPage(wpSelectComponents,
    'Servidor SAMI', 'Dirección del servidor en la red',
    'Escribe la dirección que te dio el administrador.');
  ClientPage.Add('URL del servidor:', False);
  ClientPage.Values[0] := 'http://10.2.0.62:5000';
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := False;
  if (PageID = AdminPage.ID) or (PageID = NetPage.ID) or (PageID = LdapOptPage.ID) or (PageID = LdapPage.ID) then
    Result := (not IsServer()) or ExistingConfig;
  if PageID = LdapPage.ID then
    Result := Result or (not LdapOptPage.Values[0]);
  if PageID = ClientPage.ID then
    Result := IsServer();
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  Port: Integer;
begin
  Result := True;
  if CurPageID = AdminPage.ID then
  begin
    if Trim(AdminPage.Values[0]) = '' then
    begin
      MsgBox('Indica un nombre de usuario.', mbError, MB_OK); Result := False; Exit;
    end;
    if Length(AdminPage.Values[1]) < 8 then
    begin
      MsgBox('La contraseña debe tener al menos 8 caracteres.', mbError, MB_OK); Result := False; Exit;
    end;
    if AdminPage.Values[1] <> AdminPage.Values[2] then
    begin
      MsgBox('Las contraseñas no coinciden.', mbError, MB_OK); Result := False; Exit;
    end;
  end;
  if CurPageID = NetPage.ID then
  begin
    Port := StrToIntDef(Trim(NetPage.Values[0]), 0);
    if (Port < 1) or (Port > 65535) then
    begin
      MsgBox('Puerto inválido.', mbError, MB_OK); Result := False; Exit;
    end;
  end;
  if (CurPageID = LdapPage.ID) and ((Trim(LdapPage.Values[0]) = '') or (Trim(LdapPage.Values[2]) = '')) then
  begin
    MsgBox('Servidor LDAP y sufijo UPN son obligatorios.', mbError, MB_OK); Result := False;
  end;
end;

procedure WriteEnv();
var
  Lines: TArrayOfString;
  Roles: String;
begin
  Roles := '';
  if Trim(LdapPage.Values[4]) <> '' then Roles := 'admin:' + Trim(LdapPage.Values[4]);
  if Trim(LdapPage.Values[5]) <> '' then
  begin
    if Roles <> '' then Roles := Roles + ';';
    Roles := Roles + 'supervisor:' + Trim(LdapPage.Values[5]);
  end;
  SetArrayLength(Lines, 24);
  Lines[0] := '# Configuración de SAMI (generada por el instalador)';
  Lines[1] := 'FLASK_ENV=production';
  Lines[2] := 'SECRET_KEY=' + RandomHex(64);
  Lines[3] := 'DB_ENGINE=sqlite';
  Lines[4] := '# Para MySQL: DB_ENGINE=mysql, DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, DB_NAME';
  Lines[5] := 'HOST=0.0.0.0';
  Lines[6] := 'PORT=' + Trim(NetPage.Values[0]);
  Lines[7] := 'BASE_URL=http://' + GetComputerNameString() + ':' + Trim(NetPage.Values[0]);
  Lines[8] := 'SCHEDULER_ENABLED=1';
  Lines[9] := '';
  Lines[10] := '# --- LDAP / Active Directory ---';
  if LdapOptPage.Values[0] then Lines[11] := 'LDAP_ENABLED=true' else Lines[11] := 'LDAP_ENABLED=false';
  Lines[12] := 'LDAP_SERVER=' + Trim(LdapPage.Values[0]);
  Lines[13] := 'LDAP_BASE_DN=' + Trim(LdapPage.Values[1]);
  Lines[14] := 'LDAP_UPN_SUFFIX=' + Trim(LdapPage.Values[2]);
  Lines[15] := 'LDAP_NETBIOS_DOMAIN=' + Trim(LdapPage.Values[3]);
  Lines[16] := 'LDAP_USE_SSL=false';
  Lines[17] := 'LDAP_TIMEOUT=5';
  Lines[18] := 'LDAP_ROLE_GROUPS=' + Roles;
  Lines[19] := 'LDAP_ALLOWED_GROUP=' + Trim(LdapPage.Values[6]);
  Lines[20] := 'LDAP_DEFAULT_ROLE=tecnico';
  Lines[21] := 'LDAP_AUTO_CREATE=true';
  Lines[22] := 'LDAP_SYNC_ROLES=true';
  Lines[23] := 'LDAP_LOCAL_FALLBACK=admin';
  SaveStringsToUTF8File(EnvFile(), Lines, False);
end;

procedure RunHidden(const FileName, Params: String);
var
  Code: Integer;
begin
  Exec(FileName, Params, '', SW_HIDE, ewWaitUntilTerminated, Code);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  InitFile, Exe: String;
  Init: TArrayOfString;
  Code: Integer;
begin
  if (CurStep = ssInstall) and IsServer() then
  begin
    // Actualización: detener la versión en ejecución
    RunHidden(ExpandConstant('{sys}\schtasks.exe'), '/End /TN "{#TaskName}"');
    RunHidden(ExpandConstant('{sys}\taskkill.exe'), '/F /IM SAMI.exe');
  end;

  if (CurStep = ssPostInstall) and IsServer() then
  begin
    ForceDirectories(DataDir());
    if not ExistingConfig then
      WriteEnv();

    Exe := ExpandConstant('{app}\SAMI.exe');
    WizardForm.StatusLabel.Caption := 'Inicializando la base de datos…';
    InitFile := ExpandConstant('{tmp}\sami_init.env');
    SetArrayLength(Init, 4);
    Init[0] := '# temporal (se borra al terminar)';  // 1a línea: absorbe el BOM UTF-8
    Init[1] := 'ADMIN_USER=' + Trim(AdminPage.Values[0]);
    Init[2] := 'ADMIN_PASS=' + AdminPage.Values[1];
    Init[3] := 'ADMIN_EMAIL=' + Trim(AdminPage.Values[3]);
    if ExistingConfig then
      SetArrayLength(Init, 0);
    SaveStringsToUTF8File(InitFile, Init, False);
    if not Exec(Exe, '--init "' + InitFile + '"', ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, Code) or (Code <> 0) then
      MsgBox('No se pudo inicializar la base de datos. Revisa ' + DataDir() + '\logs\servidor.log', mbError, MB_OK);
    DeleteFile(InitFile);

    WizardForm.StatusLabel.Caption := 'Registrando el servicio de arranque…';
    RunHidden(ExpandConstant('{sys}\schtasks.exe'),
      '/Create /F /TN "{#TaskName}" /SC ONSTART /RU SYSTEM /RL HIGHEST /TR "\"' + Exe + '\""');
    RunHidden(ExpandConstant('{sys}\schtasks.exe'), '/Run /TN "{#TaskName}"');

    if WizardIsTaskSelected('firewall') then
    begin
      RunHidden(ExpandConstant('{sys}\netsh.exe'), 'advfirewall firewall delete rule name="SAMI Mantenimiento"');
      RunHidden(ExpandConstant('{sys}\netsh.exe'),
        'advfirewall firewall add rule name="SAMI Mantenimiento" dir=in action=allow protocol=TCP localport=' +
        Trim(NetPage.Values[0]));
    end;
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
    MsgBox('SAMI se desinstaló. Los datos (base de datos, archivos y configuración) se conservan en ' +
           ExpandConstant('{commonappdata}\SAMI') + '. Bórralos manualmente si ya no los necesitas.',
           mbInformation, MB_OK);
end;
