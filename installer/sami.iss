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
;
;  Instalación desatendida (/VERYSILENT), además de /TYPE= y /URL=:
;   /EMPRESA="Nombre"  /PLANTA="Planta"  /CORREO=mtto@empresa.com  /ZONA=America/Mexico_City  /MONEDA=MXN
;   /PUERTO=5000  /PUERTOHTTPS=5443  /RESPALDOS="carpeta"  /HORARESPALDO=2  /DIASRESPALDO=30  /CONFIRMARPAROS=si|no
;  Desinstalación desatendida: conserva todo salvo /PURGE=config (configuración de esta PC) o /PURGE=all (también
;  la carpeta de datos: base, fotos, documentos y respaldos).
; ============================================================================
#define AppName "SAMI - Mantenimiento"
#ifndef AppVersion
  #define AppVersion "2.21.0"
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
  PlantPage: TWizardPage;
  PlantCompany, PlantName, PlantEmail, PlantPort, PlantHttps: TNewEdit;
  PlantZone, PlantCurrency: TNewComboBox;
  PlantConfirm: TNewCheckBox;
  BackupPage: TInputQueryWizardPage;
  PurgeConfig: Boolean;      // desinstalar: borrar la configuración de esta PC
  PurgeAll: Boolean;         // desinstalar: borrar también la carpeta de datos
  UninstallDataDir: String;
  PurgeConfigBox: TNewCheckBox;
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
  if (Result = '') and (PlantHttps <> nil) then
    Result := Trim(PlantHttps.Text);
  if Result = '' then
    Result := '5443';
end;

function WebPort(): String;
begin
  Result := ReadEnvValue('PORT');
  if (Result = '') and (PlantPort <> nil) then
    Result := Trim(PlantPort.Text);
  if Result = '' then
    Result := '5000';
end;

function ShareUrl(): String;
begin
  Result := 'https://' + GetComputerNameString() + ':' + HttpsPort();
end;

function LocalUrl(): String;
begin
  Result := 'http://localhost:' + WebPort();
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

function PlantLabel(X, Y, W: Integer; const Caption: String): TNewStaticText;
begin
  Result := TNewStaticText.Create(PlantPage);
  Result.Parent := PlantPage.Surface;
  Result.Left := ScaleX(X);
  Result.Top := ScaleY(Y);
  Result.Width := ScaleX(W);
  Result.Caption := Caption;
end;

function PlantEdit(X, Y, W: Integer; const Value: String): TNewEdit;
begin
  Result := TNewEdit.Create(PlantPage);
  Result.Parent := PlantPage.Surface;
  Result.Left := ScaleX(X);
  Result.Top := ScaleY(Y);
  Result.Width := ScaleX(W);
  Result.Text := Value;
end;

function PlantCombo(X, Y, W: Integer): TNewComboBox;
begin
  Result := TNewComboBox.Create(PlantPage);
  Result.Parent := PlantPage.Surface;
  Result.Left := ScaleX(X);
  Result.Top := ScaleY(Y);
  Result.Width := ScaleX(W);
  Result.Style := csDropDownList;
end;

procedure SelectByPrefix(Combo: TNewComboBox; const Value: String; Separator: String);
{ Elige el renglón cuyo código (antes del separador o entre paréntesis) coincide con Value. }
var
  I: Integer;
begin
  for I := 0 to Combo.Items.Count - 1 do
    if (Pos('(' + Value + ')', Combo.Items[I]) > 0) or (Pos(Value + Separator, Combo.Items[I]) = 1) then
    begin
      Combo.ItemIndex := I;
      Exit;
    end;
end;

function ZoneCode(): String;
var
  T: String;
begin
  T := PlantZone.Text;
  Result := Copy(T, Pos('(', T) + 1, Length(T) - Pos('(', T) - 1);
end;

function CurrencyCode(): String;
begin
  Result := Copy(PlantCurrency.Text, 1, 3);
end;

procedure CreatePlantPages(AfterID: Integer);
var
  W, H: Integer;
begin
  PlantPage := CreateCustomPage(AfterID, 'Datos de la planta',
    'Se pueden cambiar después en SAMI › Configuración. Lo que dejes vacío toma el valor de siempre.');
  W := 200; H := 210;
  PlantLabel(0, 0, 420, 'Nombre de la empresa (aparece en reportes y correos):');
  PlantCompany := PlantEdit(0, 16, 416, ExpandConstant('{param:EMPRESA|}'));
  PlantLabel(0, 46, W, 'Planta o sitio:');
  PlantName := PlantEdit(0, 62, W, ExpandConstant('{param:PLANTA|}'));
  PlantLabel(H, 46, W, 'Correo del área de mantenimiento (opcional):');
  PlantEmail := PlantEdit(H, 62, 206, ExpandConstant('{param:CORREO|}'));
  PlantLabel(0, 92, W, 'Zona horaria:');
  PlantZone := PlantCombo(0, 108, W);
  PlantZone.Items.Add('Ciudad de México (America/Mexico_City)');
  PlantZone.Items.Add('Monterrey (America/Monterrey)');
  PlantZone.Items.Add('Tijuana (America/Tijuana)');
  PlantZone.Items.Add('Cancún (America/Cancun)');
  PlantZone.Items.Add('Bogotá (America/Bogota)');
  PlantZone.Items.Add('Lima (America/Lima)');
  PlantZone.Items.Add('Santiago (America/Santiago)');
  PlantZone.Items.Add('Nueva York (America/New_York)');
  PlantZone.Items.Add('Madrid (Europe/Madrid)');
  PlantZone.Items.Add('UTC (UTC)');
  PlantZone.ItemIndex := 0;
  SelectByPrefix(PlantZone, ExpandConstant('{param:ZONA|America/Mexico_City}'), ' ');
  PlantLabel(H, 92, W, 'Moneda en que se suman los costos:');
  PlantCurrency := PlantCombo(H, 108, 206);
  PlantCurrency.Items.Add('MXN - Peso mexicano');
  PlantCurrency.Items.Add('USD - Dólar estadounidense');
  PlantCurrency.Items.Add('EUR - Euro');
  PlantCurrency.Items.Add('CAD - Dólar canadiense');
  PlantCurrency.Items.Add('GBP - Libra esterlina');
  PlantCurrency.Items.Add('JPY - Yen japonés');
  PlantCurrency.ItemIndex := 0;
  SelectByPrefix(PlantCurrency, Uppercase(ExpandConstant('{param:MONEDA|MXN}')), ' - ');
  PlantLabel(0, 138, W, 'Puerto en esta PC:');
  PlantPort := PlantEdit(0, 154, 90, ExpandConstant('{param:PUERTO|5000}'));
  PlantLabel(H, 138, W, 'Puerto para otros equipos (https):');
  PlantHttps := PlantEdit(H, 154, 90, ExpandConstant('{param:PUERTOHTTPS|5443}'));
  PlantConfirm := TNewCheckBox.Create(PlantPage);
  PlantConfirm.Parent := PlantPage.Surface;
  PlantConfirm.Left := 0;
  PlantConfirm.Top := ScaleY(186);
  PlantConfirm.Width := ScaleX(416);
  PlantConfirm.Height := ScaleY(20);
  PlantConfirm.Caption := 'Los paros de línea que reporta un líder los confirma un supervisor';
  PlantConfirm.Checked := Lowercase(ExpandConstant('{param:CONFIRMARPAROS|si}')) <> 'no';

  BackupPage := CreateInputQueryPage(PlantPage.ID, 'Respaldos', 'Copia diaria de la base de datos y los archivos',
    'SAMI guarda un respaldo cada día. Si la carpeta de datos está en esta PC, conviene que los respaldos ' +
    'vayan a otra unidad o a una carpeta de red. Vacío = dentro de la carpeta de datos.');
  BackupPage.Add('Carpeta de respaldos (opcional):', False);
  BackupPage.Add('Hora del respaldo (0 a 23):', False);
  BackupPage.Add('Conservar respaldos (días):', False);
  BackupPage.Values[0] := ExpandConstant('{param:RESPALDOS|}');
  BackupPage.Values[1] := ExpandConstant('{param:HORARESPALDO|2}');
  BackupPage.Values[2] := ExpandConstant('{param:DIASRESPALDO|30}');
end;

function IntIn(const Text: String; Low, High: Integer): Boolean;
var
  V: Integer;
begin
  V := StrToIntDef(Trim(Text), -1);
  Result := (V >= Low) and (V <= High);
end;

function SettingsFile(): String;
begin
  Result := LocalDir() + '\ajustes_instalacion.txt';
end;

procedure WriteSettingsFile();
{ Datos de la planta para «SAMI.exe --init --ajustes»: los aplica y borra el archivo. }
var
  Lines: TArrayOfString;
  Confirm: String;
begin
  if PlantConfirm.Checked then Confirm := 'true' else Confirm := 'false';
  SetArrayLength(Lines, 10);
  Lines[0] := '# Datos de la planta capturados por el instalador (SAMI los aplica y borra este archivo)';
  Lines[1] := 'company_name=' + Trim(PlantCompany.Text);
  Lines[2] := 'company.plant=' + Trim(PlantName.Text);
  Lines[3] := 'company.maintenance_email=' + Trim(PlantEmail.Text);
  Lines[4] := 'timezone=' + ZoneCode();
  Lines[5] := 'currency=' + CurrencyCode();
  Lines[6] := 'backup.folder=' + Trim(BackupPage.Values[0]);
  Lines[7] := 'backup.hour=' + Trim(BackupPage.Values[1]);
  Lines[8] := 'backup.retention_days=' + Trim(BackupPage.Values[2]);
  Lines[9] := 'line_stops.require_confirmation=' + Confirm;
  SaveStringsToUTF8File(SettingsFile(), Lines, False);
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

  CreatePlantPages(LdapPage.ID);

  ServicePage := CreateInputQueryPage(BackupPage.ID,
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
  else if (PageID = PlantPage.ID) or (PageID = BackupPage.ID) then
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
  if CurPageID = PlantPage.ID then
  begin
    Url := Trim(PlantEmail.Text);
    if (Url <> '') and ((Pos('@', Url) < 2) or (Pos('.', Copy(Url, Pos('@', Url), MaxInt)) = 0) or (Pos(' ', Url) > 0)) then
    begin
      SuppressibleMsgBox('El correo de mantenimiento no parece válido. Corrígelo o déjalo vacío.', mbError, MB_OK, IDOK);
      Result := False; Exit;
    end;
    if (not IntIn(PlantPort.Text, 1024, 65000)) or (not IntIn(PlantHttps.Text, 1024, 65000)) or
       (Trim(PlantPort.Text) = Trim(PlantHttps.Text)) then
    begin
      SuppressibleMsgBox('Los puertos deben ser números entre 1024 y 65000, distintos entre sí. ' +
             'Si no sabes cuáles usar, deja 5000 y 5443: si están ocupados SAMI elegirá otros libres.', mbError, MB_OK, IDOK);
      Result := False; Exit;
    end;
  end;
  if CurPageID = BackupPage.ID then
  begin
    if not IntIn(BackupPage.Values[1], 0, 23) then
    begin
      SuppressibleMsgBox('La hora del respaldo va de 0 a 23 (por ejemplo 2 = 2:00 de la mañana).', mbError, MB_OK, IDOK);
      Result := False; Exit;
    end;
    if not IntIn(BackupPage.Values[2], 1, 3650) then
    begin
      SuppressibleMsgBox('Los días para conservar respaldos van de 1 a 3650.', mbError, MB_OK, IDOK);
      Result := False; Exit;
    end;
    Dir := RemoveBackslashUnlessRoot(Trim(BackupPage.Values[0]));
    BackupPage.Values[0] := Dir;
    if (Dir <> '') and ((not ForceDirectories(Dir)) or (not SaveStringToFile(Dir + '\.sami_write_test', 'ok', False))) then
    begin
      SuppressibleMsgBox('No se pudo guardar en ' + Dir + '. Elige otra carpeta o déjalo vacío.', mbError, MB_OK, IDOK);
      Result := False; Exit;
    end;
    if Dir <> '' then
      DeleteFile(Dir + '\.sami_write_test');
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
  begin
    Result := Result + Space + '(empieza vacío, sin usuarios)' + NewLine + NewLine + 'Usuarios: cuentas de Windows de ' + Trim(LdapPage.Values[3]) + NewLine;
    Result := Result + NewLine + 'Planta:' + NewLine;
    if Trim(PlantCompany.Text) <> '' then
      Result := Result + Space + Trim(PlantCompany.Text) + ' ' + Trim(PlantName.Text) + NewLine;
    Result := Result + Space + 'Zona horaria ' + ZoneCode() + ' · moneda ' + CurrencyCode() + NewLine +
      Space + 'Respaldo diario a las ' + Trim(BackupPage.Values[1]) + ':00, se conservan ' + Trim(BackupPage.Values[2]) + ' días' + NewLine;
    if PlantConfirm.Checked then
      Result := Result + Space + 'Paros de línea: los confirma un supervisor' + NewLine
    else
      Result := Result + Space + 'Paros de línea: quedan confirmados al reportarlos' + NewLine;
  end;
  if MemoTasksInfo <> '' then
    Result := Result + NewLine + MemoTasksInfo;
end;

procedure WriteLocalEnv();
var
  Lines: TArrayOfString;
begin
  SetArrayLength(Lines, 11);
  Lines[0] := '# Configuración local de SAMI en esta PC (generada por el instalador)';
  Lines[1] := 'FLASK_ENV=production';
  Lines[2] := 'DB_ENGINE=sqlite';
  Lines[3] := 'SAMI_DATA_DIR=' + Trim(DataPage.Values[0]);
  Lines[4] := 'PORT=' + WebPort();
  Lines[5] := 'HOST=127.0.0.1';
  if IsServer() then
  begin
    Lines[6] := 'NET_SHARE=https';
    Lines[7] := 'BASE_URL=' + ShareUrl();
  end
  else
  begin
    Lines[6] := 'NET_SHARE=no';
    Lines[7] := 'BASE_URL=http://localhost:' + WebPort();
  end;
  Lines[8] := 'SCHEDULER_ENABLED=1';
  Lines[9] := 'HTTPS_PORT=' + HttpsPort();
  Lines[10] := '# La configuración común (LDAP) está en <carpeta de datos>\sami_shared.env';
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
      WriteSettingsFile();
      Params := Params + ' --ajustes "' + SettingsFile() + '"';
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

function UninstallParam(const Name: String): String;
{ /NOMBRE=valor en la línea de comandos del desinstalador. }
var
  I: Integer;
  P: String;
begin
  Result := '';
  for I := 1 to ParamCount do
  begin
    P := ParamStr(I);
    if CompareText(Copy(P, 1, Length(Name) + 2), '/' + Name + '=') = 0 then
      Result := Copy(P, Length(Name) + 3, MaxInt);
  end;
end;

function IsSafeDataDir(const Dir: String): Boolean;
{ Sólo se borra una carpeta que de verdad es de SAMI, nunca la raíz de una unidad ni una carpeta del sistema. }
begin
  Result := (Length(Dir) > 3) and (Dir <> RemoveBackslash(ExpandConstant('{sd}'))) and
    (CompareText(Dir, GetEnv('USERPROFILE')) <> 0) and
    (FileExists(Dir + '\sami.db') or FileExists(Dir + '\sami_shared.env') or (CompareText(Dir, LocalDir()) = 0));
end;

function OutsideThisPC(const Dir: String): Boolean;
begin
  Result := (Copy(Dir, 1, 2) = '\\') or (CompareText(Copy(Dir, 1, 2), Copy(ExpandConstant('{sd}'), 1, 2)) <> 0);
end;

procedure PurgeAllClick(Sender: TObject);
begin
  if TNewCheckBox(Sender).Checked then
    PurgeConfigBox.Checked := True;
end;

function InitializeUninstall(): Boolean;
var
  Form: TSetupForm;
  Intro, Info, Warn: TNewStaticText;
  ConfigBox, AllBox: TNewCheckBox;
  OkButton, CancelButton: TNewButton;
  Mode: String;
begin
  Result := True;
  PurgeConfig := False;
  PurgeAll := False;
  UninstallDataDir := '';
  if FileExists(EnvFile()) then
  begin
    UninstallDataDir := RemoveBackslashUnlessRoot(ReadEnvValue('SAMI_DATA_DIR'));
    if UninstallDataDir = '' then
      UninstallDataDir := LocalDir();
  end;
  Mode := Lowercase(UninstallParam('PURGE'));
  if UninstallSilent() then
  begin
    PurgeAll := Mode = 'all';
    PurgeConfig := PurgeAll or (Mode = 'config');
    Exit;
  end;

  Form := CreateCustomForm(ScaleX(470), ScaleY(268), False, True);
  try
    Form.Caption := 'Desinstalar SAMI';
    Intro := TNewStaticText.Create(Form);
    Intro.Parent := Form;
    Intro.Left := ScaleX(16); Intro.Top := ScaleY(14); Intro.Width := Form.ClientWidth - ScaleX(32);
    Intro.AutoSize := False; Intro.WordWrap := True; Intro.Height := ScaleY(32);
    Intro.Caption := 'Se quitará el programa de esta PC. Si no marcas nada, la configuración y los datos se conservan ' +
      'para volver a instalarlo después.';

    ConfigBox := TNewCheckBox.Create(Form);
    ConfigBox.Parent := Form;
    ConfigBox.Left := ScaleX(16); ConfigBox.Top := ScaleY(54); ConfigBox.Width := Form.ClientWidth - ScaleX(32);
    ConfigBox.Height := ScaleY(20);
    ConfigBox.Caption := 'Borrar también la configuración de esta PC';
    ConfigBox.Checked := (Mode = 'config') or (Mode = 'all');
    Info := TNewStaticText.Create(Form);
    Info.Parent := Form;
    Info.Left := ScaleX(34); Info.Top := ScaleY(74); Info.Width := Form.ClientWidth - ScaleX(50);
    Info.AutoSize := False; Info.WordWrap := True; Info.Height := ScaleY(30);
    Info.Caption := 'Ajustes (sami.env), registros, certificado, arranque automático, permiso del firewall y lo que quede ' +
      'en la carpeta del programa y en el registro de Windows.';

    AllBox := TNewCheckBox.Create(Form);
    AllBox.Parent := Form;
    AllBox.Left := ScaleX(16); AllBox.Top := ScaleY(112); AllBox.Width := Form.ClientWidth - ScaleX(32);
    AllBox.Height := ScaleY(20);
    AllBox.Caption := 'Borrar TODO, también los datos (base, fotos, documentos y respaldos)';
    AllBox.Font.Style := [fsBold];
    AllBox.Checked := Mode = 'all';
    PurgeConfigBox := ConfigBox;
    AllBox.OnClick := @PurgeAllClick;
    AllBox.Enabled := UninstallDataDir <> '';

    Warn := TNewStaticText.Create(Form);
    Warn.Parent := Form;
    Warn.Left := ScaleX(34); Warn.Top := ScaleY(132); Warn.Width := Form.ClientWidth - ScaleX(50);
    Warn.AutoSize := False; Warn.WordWrap := True; Warn.Height := ScaleY(80);
    if UninstallDataDir = '' then
      Warn.Caption := 'Esta PC no guarda datos de SAMI (sólo tenía el acceso directo).'
    else
    begin
      Warn.Caption := 'Carpeta de datos: ' + UninstallDataDir + #13#10 +
        'No se puede deshacer. Antes copia un respaldo si podrías necesitar la información.';
      if OutsideThisPC(UninstallDataDir) then
      begin
        Warn.Caption := Warn.Caption + #13#10 + 'ATENCIÓN: esta carpeta está en la red o en otra unidad. Si otras PCs usan ' +
          'SAMI con estos datos, también los perderán.';
        Warn.Font.Color := clRed;
      end;
    end;

    OkButton := TNewButton.Create(Form);
    OkButton.Parent := Form;
    OkButton.Width := ScaleX(90); OkButton.Height := ScaleY(24);
    OkButton.Left := Form.ClientWidth - ScaleX(16 + 90 + 8 + 90);
    OkButton.Top := Form.ClientHeight - ScaleY(36);
    OkButton.Caption := 'Desinstalar';
    OkButton.ModalResult := mrOk;
    OkButton.Default := True;
    CancelButton := TNewButton.Create(Form);
    CancelButton.Parent := Form;
    CancelButton.Width := ScaleX(90); CancelButton.Height := ScaleY(24);
    CancelButton.Left := Form.ClientWidth - ScaleX(16 + 90);
    CancelButton.Top := OkButton.Top;
    CancelButton.Caption := 'Cancelar';
    CancelButton.ModalResult := mrCancel;
    CancelButton.Cancel := True;
    Form.ActiveControl := CancelButton;

    if Form.ShowModal() <> mrOk then
    begin
      Result := False;
      Exit;
    end;
    PurgeConfig := ConfigBox.Checked or AllBox.Checked;
    PurgeAll := AllBox.Checked and (UninstallDataDir <> '');
    if PurgeAll then
      if MsgBox('Se borrará PARA SIEMPRE la carpeta de datos de SAMI:' + #13#10 + UninstallDataDir + #13#10 + #13#10 +
                'Base de datos, fotos, documentos, respaldos y los entornos de pruebas y capacitación. ' +
                'No se puede deshacer.' + #13#10 + #13#10 + '¿Borrar todo?', mbCriticalError, MB_YESNO or MB_DEFBUTTON2) <> IDYES then
        PurgeAll := False;
  finally
    Form.Free();
  end;
end;

procedure DeleteLocalConfig();
var
  Dir, App: String;
begin
  Dir := LocalDir();
  DeleteFile(Dir + '\sami.env');
  DeleteFile(Dir + '\sami.env.tmp');
  DeleteFile(Dir + '\ajustes_instalacion.txt');
  DeleteFile(Dir + '\ruta_de_datos.json');
  DelTree(Dir + '\logs', True, True, True);
  DelTree(Dir + '\tls', True, True, True);
  RegDeleteKeyIncludingSubkeys(HKCU, 'Software\SAMI');
  RegDeleteKeyIncludingSubkeys(HKCU, 'Software\PAGI\SAMI');
  if IsAdminInstallMode then
  begin
    RegDeleteKeyIncludingSubkeys(HKLM, 'Software\SAMI');
    RegDeleteKeyIncludingSubkeys(HKLM, 'Software\PAGI\SAMI');
  end;
  App := RemoveBackslash(ExpandConstant('{app}'));
  if (Length(App) > 3) and (Pos('SAMI', Uppercase(ExtractFileName(App))) > 0) then
    DelTree(App, True, True, True);
  RemoveDir(Dir);   // sólo si quedó vacía
end;

procedure DeleteAllData();
var
  Dir: String;
begin
  Dir := UninstallDataDir;
  if IsSafeDataDir(Dir) then
  begin
    DelTree(Dir + '_Pruebas', True, True, True);
    DelTree(Dir + '_Capacitacion', True, True, True);
    DelTree(Dir, True, True, True);
  end;
  DelTree(LocalDir() + '\espejo', True, True, True);
  DelTree(LocalDir() + '\pendientes', True, True, True);
  DelTree(LocalDir(), True, True, True);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep <> usPostUninstall then
    Exit;
  if PurgeConfig then
    DeleteLocalConfig();
  if PurgeAll then
    DeleteAllData();
  if PurgeAll then
    SuppressibleMsgBox('SAMI se desinstaló y se borraron su configuración y sus datos.', mbInformation, MB_OK, IDOK)
  else if PurgeConfig then
    SuppressibleMsgBox('SAMI se desinstaló y se borró la configuración de esta PC. La base de datos, archivos y respaldos ' +
           'NO se borraron: siguen en ' + UninstallDataDir + '.', mbInformation, MB_OK, IDOK)
  else
    SuppressibleMsgBox('SAMI se desinstaló de esta PC. La configuración, la base de datos, los archivos y los respaldos NO ' +
           'se borraron: si lo vuelves a instalar, todo sigue igual.', mbInformation, MB_OK, IDOK);
end;
