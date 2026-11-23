# SAMI · Manual de instalación (Windows)

**No se necesita TI ni permisos de administrador.** Basta con que los usuarios puedan guardar archivos en
la carpeta compartida de mantenimiento (`\\mercury\Mtto_Prod`).

## 1. Cómo funciona (modo "Equipo de producción", recomendado)

```
 PC 1  SAMI.exe ─┐
 PC 2  SAMI.exe ─┼──► \\mercury\Mtto_Prod\SAMI   (sami.db · uploads · respaldos · sami_shared.env)
 …     SAMI.exe ─┘
 cada PC abre http://localhost:5000 en su navegador
```

- SAMI se instala **en la carpeta del usuario** (sin administrador) y arranca solo al iniciar sesión en
  Windows (carpeta de Inicio). Escucha sólo en la propia PC: **no necesita regla de firewall**.
- Todas las PCs comparten la **misma base de datos y archivos** en la carpeta de red: lo que registra una
  PC lo ven las demás al instante.
- Para que 20 equipos convivan sobre un mismo archivo, SAMI:
  - usa conexiones cortas y el modo de diario compatible con carpetas de red;
  - asigna folios (INC-, OT-) sin choques aunque dos PCs guarden al mismo tiempo;
  - elige automáticamente **una sola PC "líder"** para alertas y respaldos (si se apaga, otra toma su lugar);
  - coordina el arranque para que no inicialicen la base todas a la vez.
- El login usa la **cuenta de Windows** (LDAP del dominio IDEAR); no hace falta que TI cree grupos: los
  perfiles se asignan dentro de SAMI.

> Limitación: en este modo no hay un servidor central, así que los **celulares** no pueden entrar. El
> escaneo de QR funciona con la cámara/webcam de la PC (en `localhost` el navegador sí permite la cámara).
> Si más adelante se quiere acceso desde celulares, instala una PC en modo **Servidor para la red**.

## 2. Primera PC

1. Ejecuta `SAMI_Setup_2.2.0.exe` (doble clic, **sin** "ejecutar como administrador").
2. Elige **Equipo de producción**.
3. **Carpeta de datos**: `\\mercury\Mtto_Prod\SAMI` (el instalador comprueba que puedas escribir).
4. **Administrador de SAMI**: usuario y contraseña (mín. 8). Es la cuenta local de respaldo.
5. **Inicio de sesión**: deja activada la cuenta de Windows (datos de IDEAR ya prellenados). Los grupos
   de AD son opcionales; déjalos vacíos.
6. Termina: SAMI abre el navegador. Entra con el administrador y ve a
   **Mantenimiento › Flujos de proceso › Puesta en marcha**.

## 3. Las demás PCs (≈ 1 minuto cada una)

Mismo instalador → **Equipo de producción** → misma carpeta `\\mercury\Mtto_Prod\SAMI`.
El instalador detecta la base existente y **sólo se une** (no pide administrador ni LDAP otra vez).

Cada persona entra con su usuario y contraseña de Windows; el administrador le asigna el perfil en
**Configuración › Usuarios** (por defecto entra como *Técnico*).

## 4. Dónde queda cada cosa

| Ruta | Contenido |
|---|---|
| `%LOCALAPPDATA%\Programs\SAMI\` | Programa (por usuario) |
| `%LOCALAPPDATA%\SAMI\sami.env` | Configuración de esta PC (puerto, carpeta de datos) |
| `%LOCALAPPDATA%\SAMI\logs\` | Bitácoras de esta PC |
| `\\mercury\Mtto_Prod\SAMI\sami.db` | Base de datos compartida |
| `\\mercury\Mtto_Prod\SAMI\sami_shared.env` | Configuración común (clave, LDAP) |
| `\\mercury\Mtto_Prod\SAMI\uploads\` | Fotos, evidencias, documentos, PDFs |
| `\\mercury\Mtto_Prod\SAMI\respaldos\` | Respaldos automáticos y manuales |
| `\\mercury\Mtto_Prod\SAMI\locks\` | Coordinación entre PCs (no borrar con SAMI abierto) |

## 5. Otros modos del instalador

- **Servidor para la red**: una PC atiende a todas (y a celulares) en `http://<pc>:5000`. Sin
  administrador funciona igual pero Windows puede bloquear las conexiones entrantes; con administrador el
  instalador crea la tarea de arranque y la regla de firewall.
- **Acceso directo**: sólo crea el ícono hacia un servidor existente.

## 6. Respaldos y restablecer a cero

- **Automático** diario (02:00 por defecto) en `respaldos\`, lo hace la PC líder. Retención configurable.
- **Manual / restaurar / descargar**: Configuración › Datos › Respaldos (restaurar pide código y contraseña).
- **Restablecer a cero**: Configuración › Datos › Restablecer a cero (3 niveles, con respaldo previo,
  habilitación previa, código, frase y contraseña).
- **Integridad**: Configuración › Datos › Información del sistema › *Verificar ahora*.

## 6.1 Correo electrónico (Outlook / Exchange de la empresa)

SAMI puede mandar correos (OT cerradas, preventivos, paros de línea, alertas) con el **servidor de correo
de la empresa**. Brevo queda como opción y se puede desactivar.

1. Centro de configuración › **Correo electrónico** (o la sección *Correo electrónico (SMTP / Outlook)*).
2. *Proveedor* = **SMTP**. Valores típicos:

| Servidor | Host | Puerto | Seguridad | Usuario / contraseña |
|---|---|---|---|---|
| Microsoft 365 (Outlook en la nube) | `smtp.office365.com` | 587 | STARTTLS | buzón y su contraseña (TI debe permitir *SMTP AUTH* en ese buzón) |
| Exchange local / relay interno | el que indique TI | 25 | ninguna | normalmente vacío (relay por IP) |

3. Guarda y usa **Enviar correo de prueba**. Si falla, la pantalla muestra el motivo en español.

- La contraseña se guarda **cifrada** en la base; dejar el campo vacío conserva la actual.
- Con *Proveedor* = **Desactivado** no se envía nada (los avisos quedan en el sistema).
- Instalaciones que ya usaban Brevo siguen funcionando igual hasta que cambies el proveedor.

## 7. Problemas comunes

| Síntoma | Solución |
|---|---|
| "El puerto 5000 lo está usando otra aplicación" | Cambia `PORT` en `%LOCALAPPDATA%\SAMI\sami.env` (p. ej. 5050) |
| No abre / no hay red | SAMI necesita llegar a `\\mercury\Mtto_Prod`; revisa que la carpeta abra en el Explorador |
| Diagnóstico | `"%LOCALAPPDATA%\Programs\SAMI\SAMI.exe" --check` muestra la base en uso y los usuarios |
