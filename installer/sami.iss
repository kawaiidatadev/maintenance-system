; ============================================================================
;  SAMI · Sistema de Asistencia al Mantenimiento Industrial — un producto de PAGI
;  (Procesos, Automatización, Gestión e Innovación). Genérico: no trae datos de ninguna empresa.
;  Instalador Windows (Inno Setup 6) — NO requiere administrador.
;
;  Formas de uso (se preguntan con palabras sencillas):
;   - server      (recomendado) se instala en UNA PC y las demás, y los celulares, lo abren
;                 con el navegador en https://NOMBRE-PC:5443 (cifrado).
;   - production  se instala en CADA PC y todas usan la misma carpeta de red.
;   - client      sólo crea el acceso directo a una PC que ya lo comparte.
;  No se crean usuarios: la primera persona que entra con su cuenta de red es administradora.
; ============================================================================
#define AppName "SAMI - Mantenimiento"
#ifndef AppVersion
  #define AppVersion "2.16.0"
#endif
#define TaskName "SAMI Servidor"

[Setup]
AppId={{6F1C2A7E-3B5D-4E8A-9C1F-5A7B2D4E6F80}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=PAGI · Procesos, Automatización, Gestión e Innovación
AppPublisherURL=https://kawaiidatadev.github.io/pagi/
AppSupportURL=https://kawaiidatadev.github.io/pagi/
AppCopyright=SAMI es un producto de PAGI
VersionInfoCompany=PAGI
VersionInfoProductName=SAMI · Gestión de mantenimiento
DefaultDirName={autopf}\SAMI
DefaultGroupName=SAMI Mantenimiento
UninstallDisplayIcon={app}\logo.ico
SetupIconFile=..\logo.ico
WizardImageFile=pagi_wizard_100.bmp,pagi_wizard_150.bmp,pagi_wizard_200.bmp
WizardSmallImageFile=pagi_small_100.bmp,pagi_small_150.bmp,pagi_small_200.bmp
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
DisableWelcomePage=no
DisableProgramGroupPage=yes
ShowLanguageDialog=no
CloseApplications=force

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Messages]
PrivilegesRequiredOverrideInstruction=¿Quién usará SAMI en esta computadora?
PrivilegesRequiredOverrideText1=Elige «Sólo para mí» si no tienes contraseña de administrador de Windows: funciona igual y es lo más común.
PrivilegesRequiredOverrideText2=Elige «Sólo para mí» si no tienes contraseña de administrador de Windows: funciona igual y es lo más común.
PrivilegesRequiredOverrideAllUsers=Para &todos los usuarios de Windows (pide administrador)
PrivilegesRequiredOverrideAllUsersRecommended=Para &todos los usuarios de Windows (pide administrador)
PrivilegesRequiredOverrideCurrentUser=Sólo para &mí (recomendado)
PrivilegesRequiredOverrideCurrentUserRecommended=Sólo para &mí (recomendado)
WelcomeLabel2=Este asistente instalará [name/ver].%n%nTe hará unas pocas preguntas y explicará cada una. No borra datos existentes.%n%nNo se crean usuarios ni contraseñas: cada persona entra con su cuenta de Windows de la empresa, y la primera que entre quedará como administradora.

[Types]
Name: "server"; Description: "Varias computadoras y celulares (recomendado)"
Name: "production"; Description: "Instalar en cada computadora"
Name: "client"; Description: "Sólo un acceso directo"

[Components]
Name: "server"; Description: "Compartir desde esta PC"; Types: server; Flags: exclusive
Name: "production"; Description: "Sólo esta PC"; Types: production; Flags: exclusive
Name: "client"; Description: "Acceso directo"; Types: client; Flags: exclusive

[Tasks]
Name: "seeddata"; Description: "Cargar los datos reales del sistema anterior (sólo si la carpeta de datos está vacía)"; Components: production server; Check: SeedAvailable; Flags: unchecked
Name: "envshortcuts"; Description: "Accesos directos a Pruebas y Capacitación (copias para practicar, separadas de los datos reales)"; Components: production server; Flags: unchecked
Name: "firewall"; Description: "Permitir que otros equipos se conecten a esta PC (Windows pedirá permiso de administrador; si no lo tienes, se puede hacer después)"; Components: server
Name: "desktopicon"; Description: "Crear acceso directo en el escritorio"

[Files]
Source: "..\_build\dist\SAMI\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Components: production server
Source: "..\logo.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\docs\MANUAL_INSTALACION.md"; DestDir: "{app}\docs"; Flags: ignoreversion
Source: "..\docs\INSTALAR_DESDE_USB.md"; DestDir: "{app}\docs"; Flags: ignoreversion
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
  UsePage: TWizardPage;
  UseRadio: array[0..2] of TNewRadioButton;
  DataPage: TInputDirWizardPage;
  ServicePage: TInputQueryWizardPage;
  LdapPage: TInputQueryWizardPage;
  ClientPage: TInputQueryWizardPage;
  ExistingConfig: Boolean;   // actualización de esta PC
  JoinExisting: Boolean;     // la carpeta de datos ya tiene una base de SAMI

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
end;

function HttpsPort(): String;
begin
  Result := ReadEnvValue('HTTPS_PORT');
  if Result = '' then
    Result := '5443';
end;

function ShareUrl(): String;
begin
  Result := 'https://' + GetComputerNameString() + ':' + HttpsPort();
end;

function LocalUrl(): String;
begin
  Result := ReadEnvValue('PORT');
  if Result = '' then
    Result := '5000';
  Result := 'http://localhost:' + Result;
end;

function SharesNow(): Boolean;
begin
  Result := IsServer() and ((not ExistingConfig) or (ReadEnvValue('NET_SHARE') = 'https'));
end;

procedure AddUse(Index, Y: Integer; const Title, Detail: String);
var
  T: TNewStaticText;
begin
  UseRadio[Index] := TNewRadioButton.Create(UsePage);
  UseRadio[Index].Parent := UsePage.Surface;
  UseRadio[Index].Top := ScaleY(Y);
  UseRadio[Index].Left := 0;
  UseRadio[Index].Width := UsePage.SurfaceWidth;
  UseRadio[Index].Height := ScaleY(20);
  UseRadio[Index].Caption := Title;
  UseRadio[Index].Font.Style := [fsBold];
  T := TNewStaticText.Create(UsePage);
  T.Parent := UsePage.Surface;
  T.AutoSize := False;
  T.WordWrap := True;
  T.Left := ScaleX(20);
  T.Top := ScaleY(Y + 21);
  T.Width := UsePage.SurfaceWidth - ScaleX(20);
  T.Height := ScaleY(46);
  T.Caption := Detail;
end;

procedure ApplyUse();
begin
  if UseRadio[0].Checked then
    WizardSelectComponents('server,!production,!client')
  else if UseRadio[1].Checked then
    WizardSelectComponents('production,!server,!client')
  else
    WizardSelectComponents('client,!server,!production');
end;

function DetectDataDir(): String;
{ Si el instalador se ejecuta desde <carpeta de datos>\instalador y esa carpeta ya tiene SAMI, se propone esa;
  si no, una carpeta en esta PC. Nada de servidores de una empresa en particular. }
var
  Parent: String;
begin
  Result := LocalDir() + '\datos';
  Parent := ExtractFileDir(ExpandConstant('{src}'));
  if (Parent <> '') and (FileExists(Parent + '\sami.db') or FileExists(Parent + '\sami_shared.env')) then
    Result := Parent;
end;

procedure FillLdapFromWindows();
{ Propone el dominio al que pertenece esta PC (variables de Windows). Si la PC no está en un dominio, queda vacío. }
var
  Dns, Logon, Netbios, Base, Rest: String;
  P: Integer;
begin
  Dns := LowerCase(Trim(GetEnv('USERDNSDOMAIN')));
  if Dns = '' then
    Exit;
  Logon := Trim(GetEnv('LOGONSERVER'));
  while (Length(Logon) > 0) and (Logon[1] = '\') do
    Delete(Logon, 1, 1);
  Netbios := UpperCase(Trim(GetEnv('USERDOMAIN')));
  if (Logon <> '') and (CompareText(Logon, GetComputerNameString()) <> 0) then
    LdapPage.Values[0] := 'ldap://' + LowerCase(Logon) + '.' + Dns
  else
    LdapPage.Values[0] := 'ldap://' + Dns;
  Base := '';
  Rest := Dns;
  repeat
    P := Pos('.', Rest);
    if P > 0 then
    begin
      Base := Base + ',DC=' + Copy(Rest, 1, P - 1);
      Delete(Rest, 1, P);
    end
    else
    begin
      Base := Base + ',DC=' + Rest;
      Rest := '';
    end;
  until Rest = '';
  Delete(Base, 1, 1);
  LdapPage.Values[1] := Base;
  LdapPage.Values[2] := Dns;
  LdapPage.Values[3] := Netbios;
end;

procedure InitializeWizard;
var
  Kind, Shared: String;
begin
  ExistingConfig := FileExists(EnvFile());
  JoinExisting := False;

  UsePage := CreateCustomPage(wpSelectDir, '¿Dónde se va a usar SAMI?', 'Elige la opción que describe lo que necesitas. Se puede cambiar después.');
  AddUse(0, 0, 'En varias computadoras y celulares  (recomendado)',
    'Se instala sólo en ESTA PC. Los demás lo abren con el navegador, sin instalar nada. ' +
    'Esta PC debe quedarse encendida y con la sesión de Windows iniciada.');
  AddUse(1, 74, 'Sólo en esta computadora, o instalarlo en cada una',
    'Cada persona instala SAMI en su PC y todas usan la misma carpeta de red. ' +
    'No funciona en celulares: su dirección (localhost) sólo existe dentro de cada PC.');
  AddUse(2, 148, 'Ya está instalado en otra PC: sólo quiero el acceso directo',
    'No instala el programa. Crea un icono que abre la dirección de la PC que ya lo comparte.');
  Kind := ExpandConstant('{param:TYPE|}');
  UseRadio[1].Checked := (Kind = 'production') or (ExistingConfig and (ReadEnvValue('NET_SHARE') <> 'https') and (ReadEnvValue('HOST') <> '0.0.0.0'));
  UseRadio[2].Checked := Kind = 'client';
  UseRadio[0].Checked := not (UseRadio[1].Checked or UseRadio[2].Checked);

  Shared := DetectDataDir();
  DataPage := CreateInputDirPage(UsePage.ID, '¿Dónde se guardan los datos?',
    'Aquí quedan la base de datos, las fotos, los documentos y los respaldos.',
    'Usa una carpeta de red si varias PCs instalarán SAMI, o si quieres que la empresa la respalde. ' +
    'Si la carpeta ya tiene datos de SAMI, se usarán tal como están: no se borran.' + #13#10 + #13#10 +
    'Para empezar vacío, elige una carpeta nueva.', False, 'SAMI');
  DataPage.Add('Carpeta de datos:');
  DataPage.Values[0] := Shared;

  LdapPage := CreateInputQueryPage(DataPage.ID,
    'Cuentas de la empresa', 'Con qué servidor se comprueban los usuarios (LDAP / Active Directory)',
    'Cada persona entra con su usuario y contraseña de Windows. SAMI no guarda contraseñas. ' +
    'Se propone el dominio al que pertenece esta PC; cámbialo sólo si TI te dio otros datos.');
  LdapPage.Add('Servidor de dominio:', False);
  LdapPage.Add('Base del directorio (Base DN):', False);
  LdapPage.Add('Lo que va después de la arroba en el usuario:', False);
  LdapPage.Add('Nombre corto del dominio:', False);
  LdapPage.Add('Grupo de red cuyos miembros serán administradores (opcional):', False);
  FillLdapFromWindows();

  ServicePage := CreateInputQueryPage(LdapPage.ID,
    'Cuenta de arranque (opcional)', 'SAMI arrancará al encender la PC, aunque nadie inicie sesión',
    'Si los datos están en una carpeta de red, escribe una cuenta de la empresa que pueda guardar ahí. ' +
    'Si están en esta PC, déjalo vacío. La contraseña la guarda Windows, no SAMI.');
  ServicePage.Add('Cuenta (DOMINIO\usuario):', False);
  ServicePage.Add('Contraseña:', True);

  ClientPage := CreateInputQueryPage(UsePage.ID,
    'Dirección de SAMI', '¿Qué PC lo comparte?',
    'Búscala en esa PC: SAMI › Inicio › Otros equipos y celular. Se ve así: https://NOMBRE-PC:5443');
  ClientPage.Add('Dirección:', False);
  ClientPage.Values[0] := ExpandConstant('{param:URL|https://}');
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := False;
  if PageID = wpSelectComponents then
    Result := True
  else if PageID = UsePage.ID then
  begin
    ApplyUse();   // valor inicial; también vale si la pregunta se omite
    Result := ExistingConfig;
  end
  else if PageID = ClientPage.ID then
    Result := RunsSami()
  else if PageID = DataPage.ID then
    Result := (not RunsSami()) or ExistingConfig
  else if PageID = LdapPage.ID then
    Result := (not RunsSami()) or ExistingConfig or JoinExisting
  else if PageID = ServicePage.ID then
    Result := (not IsServer()) or (not IsAdminInstallMode) or ExistingConfig;
end;

procedure CurPageChanged(CurPageID: Integer);
var
  S: String;
begin
  if CurPageID = wpFinished then
  begin
    if not RunsSami() then
      S := 'Se creó el acceso directo a ' + GetServerUrl('') + '.'
    else
    begin
      S := 'SAMI quedó instalado.' + #13#10 + #13#10 + 'En esta PC: icono «SAMI Mantenimiento» (' + LocalUrl() + ').' + #13#10;
      if SharesNow() then
        S := S + 'En otras PCs y celulares de la misma red: ' + ShareUrl() + #13#10 +
          'La primera vez el navegador avisará que la conexión no es privada: elige Configuración avanzada › Continuar.' + #13#10;
      if not (ExistingConfig or JoinExisting) then
        S := S + #13#10 + 'Entra tú primero: la primera persona que inicie sesión en esta PC quedará como administradora.';
    end;
    WizardForm.FinishedLabel.AutoSize := False;
    WizardForm.FinishedLabel.Height := ScaleY(170);
    WizardForm.FinishedLabel.Caption := S;
    WizardForm.RunList.Top := WizardForm.FinishedLabel.Top + ScaleY(176);
  end;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  Dir, Url: String;
begin
  Result := True;
  if CurPageID = UsePage.ID then
    ApplyUse();
  if CurPageID = DataPage.ID then
  begin
    Dir := RemoveBackslashUnlessRoot(Trim(DataPage.Values[0]));
    DataPage.Values[0] := Dir;
    if (not ForceDirectories(Dir)) or (not SaveStringToFile(Dir + '\.sami_write_test', 'ok', False)) then
    begin
      SuppressibleMsgBox('No se pudo guardar en ' + Dir + '.' + #13#10 +
             'Verifica que la carpeta exista y que tu usuario pueda guardar archivos ahí.', mbError, MB_OK, IDOK);
      Result := False; Exit;
    end;
    DeleteFile(Dir + '\.sami_write_test');
    JoinExisting := FileExists(Dir + '\sami.db');
    if JoinExisting then
      if SuppressibleMsgBox('Esta carpeta YA TIENE datos de SAMI:' + #13#10 + Dir + #13#10 + #13#10 +
             'Sí = usar esos datos (los mismos usuarios, equipos y órdenes).' + #13#10 +
             'No = elegir otra carpeta para empezar vacío.', mbConfirmation, MB_YESNO, IDYES) = IDNO then
      begin
        JoinExisting := False; Result := False; Exit;
      end;
  end;
  if (CurPageID = LdapPage.ID) and ((Trim(LdapPage.Values[0]) = '') or (Trim(LdapPage.Values[1]) = '') or (Trim(LdapPage.Values[2]) = '')) then
  begin
    SuppressibleMsgBox('El servidor, la base y el sufijo son indispensables: sin ellos nadie podría entrar.', mbError, MB_OK, IDOK);
    Result := False; Exit;
  end;
  if CurPageID = ClientPage.ID then
  begin
    Url := Lowercase(Trim(ClientPage.Values[0]));
    if ((Pos('http://', Url) <> 1) and (Pos('https://', Url) <> 1)) or (Length(Url) < 11) then
    begin
      SuppressibleMsgBox('Escribe la dirección completa, por ejemplo https://NOMBRE-PC:5443', mbError, MB_OK, IDOK);
      Result := False; Exit;
    end;
    if Pos('localhost', Url) > 0 then
    begin
      SuppressibleMsgBox('«localhost» significa esta misma PC, donde no se instalará SAMI. Escribe el nombre de la PC que lo comparte.', mbError, MB_OK, IDOK);
      Result := False; Exit;
    end;
  end;
  if (CurPageID = ServicePage.ID) and (Trim(ServicePage.Values[0]) <> '') and (ServicePage.Values[1] = '') then
  begin
    SuppressibleMsgBox('Escribe la contraseña de esa cuenta.', mbError, MB_OK, IDOK);
    Result := False;
  end;
end;

function UpdateReadyMemo(Space, NewLine, MemoUserInfoInfo, MemoDirInfo, MemoTypeInfo, MemoComponentsInfo, MemoGroupInfo, MemoTasksInfo: String): String;
begin
  if not RunsSami() then
  begin
    Result := 'Se creará un acceso directo a:' + NewLine + Space + GetServerUrl('');
    Exit;
  end;
  if ExistingConfig then
    Result := 'Actualización: se conservan la configuración y los datos de esta PC.' + NewLine + NewLine
  else if IsServer() then
    Result := 'Uso: varias computadoras y celulares. Esta PC lo comparte en' + NewLine + Space + ShareUrl() + NewLine + NewLine
  else
    Result := 'Uso: sólo esta computadora (' + LocalUrl() + ').' + NewLine + NewLine;
  Result := Result + 'Programa en:' + NewLine + Space + WizardDirValue() + NewLine + NewLine +
    'Datos en:' + NewLine + Space + GetDataDir('') + NewLine;
  if JoinExisting then
    Result := Result + Space + '(ya tiene datos: se usarán tal como están)' + NewLine
  else if not ExistingConfig then
    Result := Result + Space + '(empieza vacío, sin usuarios)' + NewLine + NewLine + 'Usuarios: cuentas de Windows de ' + Trim(LdapPage.Values[3]) + NewLine;
  if MemoTasksInfo <> '' then
    Result := Result + NewLine + MemoTasksInfo;
end;

procedure WriteLocalEnv();
var
  Lines: TArrayOfString;
begin
  SetArrayLength(Lines, 10);
  Lines[0] := '# Configuración local de SAMI en esta PC (generada por el instalador)';
  Lines[1] := 'FLASK_ENV=production';
  Lines[2] := 'DB_ENGINE=sqlite';
  Lines[3] := 'SAMI_DATA_DIR=' + Trim(DataPage.Values[0]);
  Lines[4] := 'PORT=5000';
  Lines[5] := 'HOST=127.0.0.1';
  if IsServer() then
  begin
    Lines[6] := 'NET_SHARE=https';
    Lines[7] := 'BASE_URL=' + ShareUrl();
  end
  else
  begin
    Lines[6] := 'NET_SHARE=no';
    Lines[7] := 'BASE_URL=http://localhost:5000';
  end;
  Lines[8] := 'SCHEDULER_ENABLED=1';
  Lines[9] := '# La configuración común (LDAP) está en <carpeta de datos>\sami_shared.env';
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
  if Trim(LdapPage.Values[4]) <> '' then
    Roles := 'admin:' + Trim(LdapPage.Values[4]);
  SetArrayLength(Lines, 13);
  Lines[0] := '# Configuración COMPARTIDA por todas las PCs de SAMI (generada por la primera instalación)';
  Lines[1] := 'LDAP_ENABLED=true';
  Lines[2] := 'LDAP_SERVER=' + Trim(LdapPage.Values[0]);
  Lines[3] := 'LDAP_BASE_DN=' + Trim(LdapPage.Values[1]);
  Lines[4] := 'LDAP_UPN_SUFFIX=' + Trim(LdapPage.Values[2]);
  Lines[5] := 'LDAP_NETBIOS_DOMAIN=' + Trim(LdapPage.Values[3]);
  Lines[6] := 'LDAP_USE_SSL=false';
  Lines[7] := 'LDAP_TIMEOUT=5';
  Lines[8] := 'LDAP_ROLE_GROUPS=' + Roles;
  Lines[9] := 'LDAP_DEFAULT_ROLE=tecnico';
  Lines[10] := 'LDAP_AUTO_CREATE=true';
  Lines[11] := 'LDAP_SYNC_ROLES=true';
  Lines[12] := '# Se puede cambiar desde Configuración > Seguridad y acceso > LDAP';
  SaveStringsToUTF8File(Path, Lines, False);
end;

procedure RunHidden(const FileName, Params: String);
var
  Code: Integer;
begin
  Exec(FileName, Params, '', SW_HIDE, ewWaitUntilTerminated, Code);
end;

// Instalación para todos: el instalador (administrador) crea la carpeta y sus archivos, pero SAMI corre
// con la cuenta de cada usuario. Sin esto, un usuario normal no puede escribir el log ni sami.env.
// S-1-5-32-545 = grupo Usuarios (funciona en Windows en cualquier idioma).
procedure GrantUsers();
begin
  if IsAdminInstallMode then
    RunHidden(ExpandConstant('{sys}\icacls.exe'),
      '"' + LocalDir() + '" /grant *S-1-5-32-545:(OI)(CI)M /T /C /Q');
end;

procedure OpenFirewall();
var
  Params: String;
  Code: Integer;
begin
  Params := 'advfirewall firewall add rule name="SAMI Mantenimiento" dir=in action=allow protocol=TCP localport=' + HttpsPort() + ' profile=domain,private';
  if IsAdminInstallMode then
  begin
    RunHidden(ExpandConstant('{sys}\netsh.exe'), 'advfirewall firewall delete rule name="SAMI Mantenimiento"');
    RunHidden(ExpandConstant('{sys}\netsh.exe'), Params);
  end
  else if not WizardSilent() then
    // Windows pide permiso; si se rechaza, la instalación sigue y se puede hacer después
    if not ShellExec('runas', ExpandConstant('{sys}\netsh.exe'), Params, '', SW_HIDE, ewWaitUntilTerminated, Code) then
      MsgBox('No se dio el permiso para que otros equipos se conecten. SAMI funcionará en esta PC; ' +
             'el comando para darlo después está en SAMI › Otros equipos y celular.', mbInformation, MB_OK);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Exe, Params: String;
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
    if not ExistingConfig then
      RunHidden(Exe, '--puertos');   // si otro programa usa el 5000, toma otro libre
    WizardForm.StatusLabel.Caption := 'Preparando la base de datos…';
    if not (ExistingConfig or JoinExisting) then
    begin
      Params := '--init';
      if WizardIsTaskSelected('seeddata') then
        Params := Params + ' --seed "' + ExpandConstant('{app}\seed') + '"';
      if (not Exec(Exe, Params, ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, Code)) or (Code <> 0) then
        SuppressibleMsgBox('No se pudo preparar la base de datos. Revisa ' + LocalDir() + '\logs\servidor.log', mbError, MB_OK, IDOK);
    end;
    // Después de --puertos/--init, que crean archivos como administrador (también corrige instalaciones previas)
    GrantUsers();

    if IsServer() and WizardIsTaskSelected('firewall') then
      OpenFirewall();
    if IsServer() and IsAdminInstallMode and (not ExistingConfig) then
    begin
      WizardForm.StatusLabel.Caption := 'Registrando el arranque automático…';
      if Trim(ServicePage.Values[0]) <> '' then
        Exec(ExpandConstant('{sys}\schtasks.exe'),
          '/Create /F /TN "{#TaskName}" /SC ONSTART /RL HIGHEST /RU "' + Trim(ServicePage.Values[0]) +
          '" /RP "' + ServicePage.Values[1] + '" /TR "\"' + Exe + '\""', '', SW_HIDE, ewWaitUntilTerminated, Code)
      else
        RunHidden(ExpandConstant('{sys}\schtasks.exe'),
          '/Create /F /TN "{#TaskName}" /SC ONSTART /RU SYSTEM /RL HIGHEST /TR "\"' + Exe + '\""');
    end;
    // Tasas de cambio en segundo plano (oculto, sin esperar): al abrir SAMI ya están al día si hay internet
    Exec(Exe, '--tasas', ExpandConstant('{app}'), SW_HIDE, ewNoWait, Code);
    if IsServer() and IsAdminInstallMode then
      RunHidden(ExpandConstant('{sys}\schtasks.exe'), '/Run /TN "{#TaskName}"')
    else
      // Iniciar ya en segundo plano (después arranca solo con la sesión de Windows)
      Exec(Exe, '', ExpandConstant('{app}'), SW_HIDE, ewNoWait, Code);
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
    SuppressibleMsgBox('SAMI se desinstaló de esta PC. La base de datos, archivos y respaldos NO se borraron: ' +
           'siguen en la carpeta de datos que elegiste al instalar.', mbInformation, MB_OK, IDOK);
end;
