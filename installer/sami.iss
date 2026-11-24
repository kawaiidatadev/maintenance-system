; ============================================================================
;  SAMI · Sistema de Asistencia al Mantenimiento Industrial
;  Instalador Windows (Inno Setup 6) — NO requiere administrador.
;
;  Modos:
;   - Equipo de producción (recomendado, sin TI): SAMI corre en cada PC en
;     http://localhost:<puerto> y todas comparten base de datos y archivos en la
;     carpeta de red (\\mercury\Mtto_Prod\SAMI). Arranca con la sesión de Windows.
;     No necesita firewall, cuenta de servicio ni permisos de administrador.
;   - Servidor para la red: una PC atiende a las demás y a celulares.
;     (Con administrador: tarea de arranque y regla de firewall.)
;   - Acceso directo: sólo crea el acceso a un servidor existente.
; ============================================================================
#define AppName "SAMI - Mantenimiento"
#ifndef AppVersion
  #define AppVersion "2.8.0"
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
; Sin administrador por defecto; quien tenga admin puede elegir "para todos los usuarios"
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog commandline
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern
DisableProgramGroupPage=yes
ShowLanguageDialog=no
CloseApplications=force

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Types]
Name: "production"; Description: "Equipo de producción: SAMI en esta PC con datos compartidos en la red (recomendado, sin TI)"
Name: "server"; Description: "Servidor para la red: esta PC atiende a otras PCs y celulares"
Name: "client"; Description: "Acceso directo a un servidor SAMI existente"

[Components]
Name: "production"; Description: "Equipo de producción"; Types: production; Flags: exclusive
Name: "server"; Description: "Servidor de red"; Types: server; Flags: exclusive
Name: "client"; Description: "Acceso de cliente"; Types: client; Flags: exclusive

[Tasks]
Name: "seeddata"; Description: "Cargar los datos reales del sistema anterior (sólo si la carpeta de datos está vacía)"; Components: production server; Check: SeedAvailable; Flags: unchecked
Name: "envshortcuts"; Description: "Accesos directos a los entornos de Pruebas y Capacitación"; Components: production server
Name: "firewall"; Description: "Permitir el acceso desde otras computadoras (regla de firewall, requiere administrador)"; Components: server; Check: IsAdminInstallMode
Name: "desktopicon"; Description: "Crear acceso directo en el escritorio"

[Files]
Source: "..\_build\dist\SAMI\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Components: production server
Source: "..\logo.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\docs\MANUAL_INSTALACION.md"; DestDir: "{app}\docs"; Flags: ignoreversion
#if FileExists(AddBackslash(SourcePath) + "..\_build\seed\sami.db") && Defined(WithSeed)
Source: "..\_build\seed\sami.db"; DestDir: "{app}\seed"; Flags: ignoreversion; Components: production server
Source: "..\_build\seed\uploads\*"; DestDir: "{app}\seed\uploads"; Flags: ignoreversion recursesubdirs createallsubdirs skipifsourcedoesntexist; Components: production server
#endif

[Icons]
Name: "{autoprograms}\SAMI Mantenimiento"; Filename: "{app}\SAMI.exe"; Parameters: "--open"; IconFilename: "{app}\logo.ico"; Components: production server
Name: "{autodesktop}\SAMI Mantenimiento"; Filename: "{app}\SAMI.exe"; Parameters: "--open"; IconFilename: "{app}\logo.ico"; Tasks: desktopicon; Components: production server
; Arranque automático en segundo plano con la sesión de Windows (sin admin)
Name: "{autostartup}\SAMI (segundo plano)"; Filename: "{app}\SAMI.exe"; IconFilename: "{app}\logo.ico"; Components: production server; Check: UseStartupFolder
Name: "{autoprograms}\SAMI - Pruebas"; Filename: "{app}\SAMI.exe"; Parameters: "--open --env pruebas"; IconFilename: "{app}\logo.ico"; Components: production server; Tasks: envshortcuts
Name: "{autoprograms}\SAMI - Capacitación"; Filename: "{app}\SAMI.exe"; Parameters: "--open --env capacitacion"; IconFilename: "{app}\logo.ico"; Components: production server; Tasks: envshortcuts
Name: "{autoprograms}\SAMI - Carpeta de datos"; Filename: "{code:GetDataDir}"; Components: production server
Name: "{autoprograms}\Desinstalar SAMI"; Filename: "{uninstallexe}"

[INI]
Filename: "{autoprograms}\SAMI Mantenimiento.url"; Section: "InternetShortcut"; Key: "URL"; String: "{code:GetServerUrl}"; Components: client
Filename: "{autoprograms}\SAMI Mantenimiento.url"; Section: "InternetShortcut"; Key: "IconFile"; String: "{app}\logo.ico"; Components: client
Filename: "{autoprograms}\SAMI Mantenimiento.url"; Section: "InternetShortcut"; Key: "IconIndex"; String: "0"; Components: client
Filename: "{autodesktop}\SAMI Mantenimiento.url"; Section: "InternetShortcut"; Key: "URL"; String: "{code:GetServerUrl}"; Components: client; Tasks: desktopicon
Filename: "{autodesktop}\SAMI Mantenimiento.url"; Section: "InternetShortcut"; Key: "IconFile"; String: "{app}\logo.ico"; Components: client; Tasks: desktopicon
Filename: "{autodesktop}\SAMI Mantenimiento.url"; Section: "InternetShortcut"; Key: "IconIndex"; String: "0"; Components: client; Tasks: desktopicon

[Run]
Filename: "{app}\SAMI.exe"; Parameters: "--open"; Description: "Abrir SAMI en el navegador"; Flags: postinstall nowait skipifsilent; Components: production server
Filename: "{code:GetServerUrl}"; Description: "Abrir SAMI en el navegador"; Flags: postinstall nowait skipifsilent shellexec; Components: client

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM SAMI.exe"; Flags: runhidden; RunOnceId: "KillSami"
Filename: "{sys}\schtasks.exe"; Parameters: "/Delete /F /TN ""{#TaskName}"""; Flags: runhidden; RunOnceId: "DelTask"
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""SAMI Mantenimiento"""; Flags: runhidden; RunOnceId: "DelFw"

[Code]
var
  DataPage: TInputQueryWizardPage;
  AdminPage: TInputQueryWizardPage;
  NetPage: TInputQueryWizardPage;
  ServicePage: TInputQueryWizardPage;
  LdapOptPage: TInputOptionWizardPage;
  LdapPage: TInputQueryWizardPage;
  ClientPage: TInputQueryWizardPage;
  ExistingConfig: Boolean;   // actualización de esta PC
  JoinExisting: Boolean;     // la carpeta de datos ya tiene una base de SAMI (otra PC la creó)

function LocalDir(): String;
begin
  if IsAdminInstallMode then
    Result := ExpandConstant('{commonappdata}\SAMI')
  else
    Result := ExpandConstant('{localappdata}\SAMI');
end;

function EnvFile(): String;
begin
  Result := LocalDir() + '\sami.env';
end;

function IsProduction(): Boolean;
begin
  Result := WizardIsComponentSelected('production');
end;

function IsServer(): Boolean;
begin
  Result := WizardIsComponentSelected('server');
end;

function RunsSami(): Boolean;
begin
  Result := IsProduction() or IsServer();
end;

function UseStartupFolder(): Boolean;
begin
  // El servidor con admin usa tarea programada; todo lo demás, la carpeta de Inicio
  Result := IsProduction() or (IsServer() and not IsAdminInstallMode);
end;

function SeedAvailable(): Boolean;
begin
  #if FileExists(AddBackslash(SourcePath) + "..\_build\seed\sami.db") && Defined(WithSeed)
  Result := not JoinExisting;
  #else
  Result := False;
  #endif
end;

function IsUncPath(const P: String): Boolean;
begin
  Result := (Copy(P, 1, 2) = '\\') or (Copy(P, 1, 2) = '//');
end;

function ReadEnvValue(const Key: String): String;
var
  Lines: TArrayOfString;
  I: Integer;
begin
  Result := '';
  if LoadStringsFromFile(EnvFile(), Lines) then
    for I := 0 to GetArrayLength(Lines) - 1 do
      if Pos(Key + '=', Lines[I]) = 1 then
        Result := Copy(Lines[I], Length(Key) + 2, MaxInt);
end;

function GetDataDir(Param: String): String;
begin
  if ExistingConfig then
    Result := ReadEnvValue('SAMI_DATA_DIR')
  else
    Result := Trim(DataPage.Values[0]);
  if Result = '' then
    Result := LocalDir();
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
  JoinExisting := False;

  DataPage := CreateInputQueryPage(wpSelectComponents,
    'Ubicación de los datos', 'Carpeta compartida donde vive SAMI',
    'Todas las PCs de producción deben usar la MISMA carpeta. Si otra PC ya instaló SAMI ahí, ' +
    'esta se unirá automáticamente a esa base de datos.');
  DataPage.Add('Carpeta de datos:', False);
  DataPage.Values[0] := '\\mercury\Mtto_Prod\SAMI';

  AdminPage := CreateInputQueryPage(DataPage.ID,
    'Administrador de SAMI', 'Primera instalación: cuenta para administrar el sistema',
    'Los usuarios entrarán con su cuenta de Windows (LDAP). Esta cuenta local sirve para la primera ' +
    'configuración y como respaldo. Guárdala en un lugar seguro.');
  AdminPage.Add('Usuario:', False);
  AdminPage.Add('Contraseña (mínimo 8 caracteres):', True);
  AdminPage.Add('Confirmar contraseña:', True);
  AdminPage.Add('Correo (opcional):', False);
  AdminPage.Values[0] := 'admin';

  NetPage := CreateInputQueryPage(AdminPage.ID,
    'Puerto', 'Puerto local de SAMI',
    'Normalmente no hay que cambiarlo. Cambia sólo si otra aplicación ya usa el 5000.');
  NetPage.Add('Puerto:', False);
  NetPage.Values[0] := '5000';

  ServicePage := CreateInputQueryPage(NetPage.ID,
    'Cuenta del servicio (opcional)', 'Sólo para el modo servidor instalado para todos los usuarios',
    'Si los datos están en una carpeta de red, indica una cuenta de dominio con acceso a ella. ' +
    'Vacío = cuenta SYSTEM.');
  ServicePage.Add('Cuenta (DOMINIO\usuario):', False);
  ServicePage.Add('Contraseña:', True);

  LdapOptPage := CreateInputOptionPage(ServicePage.ID,
    'Inicio de sesión', 'Autenticación con la cuenta de Windows',
    'Con LDAP cada persona entra con su usuario y contraseña de Windows. No requiere que TI cree nada: ' +
    'los perfiles se asignan dentro de SAMI.', False, False);
  LdapOptPage.Add('Usar la cuenta de Windows (LDAP / Active Directory)');
  LdapOptPage.Values[0] := True;

  LdapPage := CreateInputQueryPage(LdapOptPage.ID,
    'LDAP / Active Directory', 'Datos del dominio (detectados para IDEAR)',
    'Los grupos son opcionales: si no existen, todos entran como "técnico" y el administrador ' +
    'asigna perfiles en Configuración › Usuarios.');
  LdapPage.Add('Servidor(es) LDAP:', False);
  LdapPage.Add('Base DN:', False);
  LdapPage.Add('Sufijo UPN (usuario@sufijo):', False);
  LdapPage.Add('Dominio NetBIOS:', False);
  LdapPage.Add('Grupo AD → Administrador (opcional):', False);
  LdapPage.Add('Grupo AD → Supervisor (opcional):', False);
  LdapPage.Values[0] := 'ldap://Stardust.Idear.local';
  LdapPage.Values[1] := 'DC=Idear,DC=local';
  LdapPage.Values[2] := 'idear.local';
  LdapPage.Values[3] := 'IDEAR';
  LdapPage.Values[4] := '';
  LdapPage.Values[5] := '';

  ClientPage := CreateInputQueryPage(wpSelectComponents,
    'Servidor SAMI', 'Dirección del servidor en la red', 'Escribe la dirección del servidor SAMI.');
  ClientPage.Add('URL del servidor:', False);
  ClientPage.Values[0] := 'http://localhost:5000';
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := False;
  if PageID = ClientPage.ID then
    Result := RunsSami()
  else if PageID = DataPage.ID then
    Result := (not RunsSami()) or ExistingConfig
  else if PageID = NetPage.ID then
    Result := (not RunsSami()) or ExistingConfig
  else if (PageID = AdminPage.ID) or (PageID = LdapOptPage.ID) then
    Result := (not RunsSami()) or ExistingConfig or JoinExisting
  else if PageID = LdapPage.ID then
    Result := (not RunsSami()) or ExistingConfig or JoinExisting or (not LdapOptPage.Values[0])
  else if PageID = ServicePage.ID then
    Result := (not IsServer()) or (not IsAdminInstallMode) or ExistingConfig;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  Port: Integer;
  Dir: String;
begin
  Result := True;
  if CurPageID = DataPage.ID then
  begin
    Dir := Trim(DataPage.Values[0]);
    if Dir = '' then
    begin
      MsgBox('Indica la carpeta de datos.', mbError, MB_OK); Result := False; Exit;
    end;
    if (not ForceDirectories(Dir)) or (not SaveStringToFile(Dir + '\.sami_write_test', 'ok', False)) then
    begin
      MsgBox('No se pudo escribir en ' + Dir + '.' + #13#10 +
             'Verifica que la ruta exista y que tu usuario pueda guardar archivos ahí.', mbError, MB_OK);
      Result := False; Exit;
    end;
    DeleteFile(Dir + '\.sami_write_test');
    JoinExisting := FileExists(Dir + '\sami.db');
    if JoinExisting then
      MsgBox('Ya existe una base de SAMI en esta carpeta.' + #13#10 +
             'Esta PC se unirá a ella con la configuración existente.', mbInformation, MB_OK);
  end;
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
    if (Port < 1024) or (Port > 65535) then
    begin
      MsgBox('Puerto inválido (1024 a 65535).', mbError, MB_OK); Result := False; Exit;
    end;
  end;
  if (CurPageID = ServicePage.ID) and (Trim(ServicePage.Values[0]) <> '') and (ServicePage.Values[1] = '') then
  begin
    MsgBox('Escribe la contraseña de la cuenta de servicio.', mbError, MB_OK); Result := False;
  end;
end;

procedure WriteLocalEnv();
var
  Lines: TArrayOfString;
begin
  SetArrayLength(Lines, 9);
  Lines[0] := '# Configuración local de SAMI en esta PC (generada por el instalador)';
  Lines[1] := 'FLASK_ENV=production';
  Lines[2] := 'DB_ENGINE=sqlite';
  Lines[3] := 'SAMI_DATA_DIR=' + Trim(DataPage.Values[0]);
  Lines[4] := 'PORT=' + Trim(NetPage.Values[0]);
  if IsServer() then
  begin
    Lines[5] := 'HOST=0.0.0.0';
    Lines[6] := 'BASE_URL=http://' + GetComputerNameString() + ':' + Trim(NetPage.Values[0]);
  end
  else
  begin
    Lines[5] := 'HOST=127.0.0.1';
    Lines[6] := 'BASE_URL=http://localhost:' + Trim(NetPage.Values[0]);
  end;
  Lines[7] := 'SCHEDULER_ENABLED=1';
  Lines[8] := '# La configuración común (clave, LDAP) está en <carpeta de datos>\sami_shared.env';
  SaveStringsToUTF8File(EnvFile(), Lines, False);
end;

procedure WriteSharedEnv();
var
  Lines: TArrayOfString;
  Path, Roles: String;
begin
  Path := Trim(DataPage.Values[0]) + '\sami_shared.env';
  if FileExists(Path) then
    Exit;
  Roles := '';
  if Trim(LdapPage.Values[4]) <> '' then Roles := 'admin:' + Trim(LdapPage.Values[4]);
  if Trim(LdapPage.Values[5]) <> '' then
  begin
    if Roles <> '' then Roles := Roles + ';';
    Roles := Roles + 'supervisor:' + Trim(LdapPage.Values[5]);
  end;
  SetArrayLength(Lines, 16);
  Lines[0] := '# Configuración COMPARTIDA por todas las PCs de SAMI (generada por la primera instalación)';
  Lines[1] := 'SECRET_KEY=' + RandomHex(64);
  if LdapOptPage.Values[0] then Lines[2] := 'LDAP_ENABLED=true' else Lines[2] := 'LDAP_ENABLED=false';
  Lines[3] := 'LDAP_SERVER=' + Trim(LdapPage.Values[0]);
  Lines[4] := 'LDAP_BASE_DN=' + Trim(LdapPage.Values[1]);
  Lines[5] := 'LDAP_UPN_SUFFIX=' + Trim(LdapPage.Values[2]);
  Lines[6] := 'LDAP_NETBIOS_DOMAIN=' + Trim(LdapPage.Values[3]);
  Lines[7] := 'LDAP_USE_SSL=false';
  Lines[8] := 'LDAP_TIMEOUT=5';
  Lines[9] := 'LDAP_ROLE_GROUPS=' + Roles;
  Lines[10] := 'LDAP_ALLOWED_GROUP=';
  Lines[11] := 'LDAP_DEFAULT_ROLE=tecnico';
  Lines[12] := 'LDAP_AUTO_CREATE=true';
  Lines[13] := 'LDAP_SYNC_ROLES=true';
  Lines[14] := 'LDAP_LOCAL_FALLBACK=admin';
  Lines[15] := '# Estos valores se pueden sobrescribir desde Configuración > Seguridad y acceso > LDAP';
  SaveStringsToUTF8File(Path, Lines, False);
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
  if (CurStep = ssInstall) and RunsSami() then
  begin
    // Actualización: detener la instancia de este usuario / equipo
    RunHidden(ExpandConstant('{sys}\taskkill.exe'), '/F /IM SAMI.exe');
    if IsAdminInstallMode then
      RunHidden(ExpandConstant('{sys}\schtasks.exe'), '/End /TN "{#TaskName}"');
  end;

  if (CurStep = ssPostInstall) and RunsSami() then
  begin
    ForceDirectories(LocalDir() + '\logs');
    if not ExistingConfig then
    begin
      WriteLocalEnv();
      if not JoinExisting then
        WriteSharedEnv();
    end;

    Exe := ExpandConstant('{app}\SAMI.exe');
    WizardForm.StatusLabel.Caption := 'Preparando la base de datos…';
    InitFile := ExpandConstant('{tmp}\sami_init.env');
    if ExistingConfig or JoinExisting then
      SetArrayLength(Init, 1)
    else
    begin
      SetArrayLength(Init, 4);
      Init[1] := 'ADMIN_USER=' + Trim(AdminPage.Values[0]);
      Init[2] := 'ADMIN_PASS=' + AdminPage.Values[1];
      Init[3] := 'ADMIN_EMAIL=' + Trim(AdminPage.Values[3]);
    end;
    Init[0] := '# temporal (se borra al terminar)';  // 1a línea: absorbe el BOM UTF-8
    SaveStringsToUTF8File(InitFile, Init, False);
    if WizardIsTaskSelected('seeddata') and (not JoinExisting) and (not ExistingConfig) then
      InitFile := InitFile + '" --seed "' + ExpandConstant('{app}\seed');
    if (not Exec(Exe, '--init "' + InitFile + '"', ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, Code)) or (Code <> 0) then
      MsgBox('No se pudo preparar la base de datos. Revisa ' + LocalDir() + '\logs\servidor.log', mbError, MB_OK);
    DeleteFile(ExpandConstant('{tmp}\sami_init.env'));

    if IsServer() and IsAdminInstallMode and (not ExistingConfig) then
    begin
      WizardForm.StatusLabel.Caption := 'Registrando el servicio de arranque…';
      if Trim(ServicePage.Values[0]) <> '' then
        Exec(ExpandConstant('{sys}\schtasks.exe'),
          '/Create /F /TN "{#TaskName}" /SC ONSTART /RL HIGHEST /RU "' + Trim(ServicePage.Values[0]) +
          '" /RP "' + ServicePage.Values[1] + '" /TR "\"' + Exe + '\""', '', SW_HIDE, ewWaitUntilTerminated, Code)
      else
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
    end
    else
      // Iniciar ya en segundo plano (después arranca solo con la sesión de Windows)
      Exec(Exe, '', ExpandConstant('{app}'), SW_HIDE, ewNoWait, Code);
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
    MsgBox('SAMI se desinstaló de esta PC. La base de datos, archivos y respaldos compartidos NO se borraron ' +
           '(siguen en la carpeta de datos, p. ej. \\mercury\Mtto_Prod\SAMI).', mbInformation, MB_OK);
end;
