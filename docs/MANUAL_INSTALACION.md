# SAMI · Manual de instalación (Windows)

**No se necesita TI ni permisos de administrador.** Basta con que los usuarios puedan guardar archivos en
la carpeta compartida que elija tu empresa (por ejemplo `\\servidor\Mantenimiento`).

## 1. Dos formas de usarlo

**A. Varias computadoras y celulares (recomendado).** Se instala en una PC; los demás abren
`https://NOMBRE-PC:5443` con el navegador. Esa PC debe quedarse encendida y con la sesión iniciada.

```
 PC anfitriona  SAMI.exe ──► carpeta de datos (local o de red)
   ▲  http://localhost:5000      (sólo en esa PC)
   ├─ otras PCs   https://NOMBRE-PC:5443
   └─ celulares   https://10.0.x.x:5443   (mismo Wi‑Fi)
```

- La conexión de red va **cifrada** y permite usar la cámara del celular para los QR. El certificado lo
  genera la propia PC, así que el navegador avisa la primera vez. Si TI da un certificado de la empresa,
  se pone en `sami.env` con `SSL_CERT=` y `SSL_KEY=` y el aviso desaparece.
- Para que otros equipos entren, Windows debe permitir el puerto 5443 (una vez, con administrador).

**B. Instalar en cada computadora.** Cada PC tiene SAMI y todas usan la misma carpeta de red
(`\\servidor\Mantenimiento\SAMI`). No necesita firewall ni una PC siempre encendida, pero **no sirve para
celulares**. Folios, alertas y respaldos se coordinan para que las PCs no choquen.

Se cambia de una a otra en **Inicio › Otros equipos y celular**, desde la PC donde corre SAMI.

## 2. Acceso: sólo con la cuenta de red

- No existen cuentas ni contraseñas propias de SAMI, y en ninguna pantalla se cambian contraseñas.
- Instalación nueva = cero usuarios. La **primera persona que entra en la PC donde se instaló** queda como
  administradora. Los demás entran después como *Técnico* y el administrador les da su perfil.
- Nombre, correo, departamento y teléfonos que entrega el directorio quedan bloqueados en SAMI.
- Si el dominio no responde, nadie puede entrar: la PC debe estar en la red de la empresa.
- La consulta al dominio usa `ldap://` (sin cifrar entre la PC de SAMI y el servidor de dominio) porque hoy
  el servidor no tiene certificado. Cuando TI lo instale, activa **LDAPS** en Configuración › LDAP.

## 3. Si el administrador deja la empresa

1. Lo normal: **dos administradores**. Uno entrega los pendientes del otro y desactiva su cuenta.
2. **Sucesores en orden** (Administrar › Sucesión): si ningún administrador está disponible (cuenta dada de
   baja en la red, o sin entrar en 45 días, configurable), al sucesor se le ofrece asumir al iniciar sesión.
3. Opcional: un **grupo del directorio** ligado al perfil Administrador; TI agrega a la persona al grupo.
4. Último recurso, en una PC con SAMI: `SAMI.exe --heredar usuario`. Sólo funciona si no queda ningún
   administrador disponible.

Nadie pierde el cargo automáticamente; todo queda en la bitácora.

## 4. Dónde queda cada cosa

| Ruta | Contenido |
|---|---|
| `%LOCALAPPDATA%\Programs\SAMI\` | Programa (por usuario) |
| `%LOCALAPPDATA%\SAMI\sami.env` | Configuración de esta PC (puerto, carpeta de datos) |
| `%LOCALAPPDATA%\SAMI\logs\` | Bitácoras de esta PC |
| `\\servidor\Mantenimiento\SAMI\sami.db` | Base de datos compartida |
| `\\servidor\Mantenimiento\SAMI\sami_shared.env` | Configuración común (LDAP) |
| `\\servidor\Mantenimiento\SAMI\secret.key` | Clave de las sesiones (se crea sola) |
| `\\servidor\Mantenimiento\SAMI\uploads\` | Fotos, evidencias, documentos, PDFs |
| `\\servidor\Mantenimiento\SAMI\respaldos\` | Respaldos automáticos y manuales |
| `\\servidor\Mantenimiento\SAMI\locks\` | Coordinación entre PCs (no borrar con SAMI abierto) |

## 5. Preguntas del instalador y desinstalación (2.21)

En una instalación nueva (carpeta de datos vacía) el asistente pregunta, además de la carpeta y el dominio:

- **Datos de la planta:** nombre de la empresa, planta, correo del área de mantenimiento, zona horaria, moneda en
  que se suman los costos, puertos (5000 en la PC y 5443 para otros equipos; si están ocupados SAMI toma otros) y si
  los paros de línea que reporta un líder los confirma un supervisor.
- **Respaldos:** carpeta (vacío = dentro de la carpeta de datos), hora del respaldo diario y días que se conservan.

Todo se puede cambiar después en **Configuración**. Si la carpeta ya tiene datos de SAMI, estas preguntas no
aparecen: se respeta lo que ya está configurado.

Instalación desatendida (por ejemplo, para TI):

```
SAMI_Setup_2.21.0.exe /VERYSILENT /TYPE=server /EMPRESA="Mi empresa" /PLANTA="Planta Norte" /CORREO=mtto@empresa.com
    /ZONA=America/Monterrey /MONEDA=MXN /PUERTO=5000 /PUERTOHTTPS=5443 /RESPALDOS="D:\Respaldos SAMI"
    /HORARESPALDO=2 /DIASRESPALDO=30 /CONFIRMARPAROS=si
```

**Desinstalar.** El desinstalador pregunta qué más borrar:

| Opción | Qué se borra |
|---|---|
| Nada marcado (lo normal) | Sólo el programa. La configuración y los datos se conservan para volver a instalar. |
| Borrar la configuración de esta PC | Además `sami.env`, bitácoras, certificado, arranque automático, permiso del firewall, lo que quede en la carpeta del programa y las claves `Software\SAMI` del registro de Windows. Los datos se conservan. |
| Borrar TODO | Además la carpeta de datos (base, fotos, documentos, respaldos) y las de Pruebas y Capacitación. Pide una segunda confirmación y avisa si la carpeta está en la red, porque otras PCs podrían estar usándola. No se puede deshacer. |

Desatendido: `unins000.exe /VERYSILENT` conserva todo; `/PURGE=config` borra la configuración de esta PC y
`/PURGE=all` borra también los datos.

## 5.1 Respuestas propuestas, listas y ventana propia (2.22)

**El asistente propone las respuestas.** Mientras se contestan las primeras páginas, el instalador revisa (sólo
lectura, sin enviar nada fuera de la red) la cuenta de red de quien instala, la configuración de Windows y esta PC:

| Campo | De dónde se propone |
|---|---|
| Empresa, planta | Directorio de la empresa (empresa, oficina, sitio, ciudad) o la organización registrada en Windows |
| Correo de mantenimiento | Se **sugieren** `mantenimiento@` y `mtto@` con el dominio del correo de quien instala; no se elige solo |
| Zona horaria, moneda | Zona horaria y país de la configuración regional de Windows |
| Puertos | El primero libre (5000, 5050, 5070… y 5443, 5453…) |
| Grupo administrador | Lista de los grupos de red de quien instala (también se puede escribir) |
| Carpeta de respaldos | Lista con las otras unidades de la PC y de red, con su espacio libre, y botón **Examinar…** |
| Hora y días de respaldo | Listas (00:00–23:00; 7, 15, 30, 60, 90, 180 o 365 días) |
| Cuenta de arranque | `DOMINIO\usuario` de quien instala, si la carpeta de datos está en la red |

Todo se puede cambiar antes de seguir. Sin dominio o sin respuesta en 8 segundos, simplemente no se propone nada.

**Instalar varias plantas igual.** Al terminar, el instalador deja `sami_respuestas.ini` en la carpeta de datos
(sin contraseñas). Copiado junto a `SAMI_Setup_X.exe`, la siguiente instalación toma esas respuestas. Orden de
prioridad: parámetro de la línea de comandos › `sami_respuestas.ini` › lo detectado › el valor de siempre.

```
[SAMI]
TYPE=server
EMPRESA=Mi empresa
PLANTA=Planta Norte
ZONA=America/Monterrey
MONEDA=MXN
DIASRESPALDO=30
GRUPOADMIN=Mantenimiento-Admins
```

**SAMI en su propia ventana.** La casilla «Abrir SAMI en su propia ventana» (marcada) hace que el acceso directo
abra SAMI como una aplicación: sin barra de direcciones ni pestañas, con su ícono en la barra de tareas y un
perfil propio que no se mezcla con el navegador de la persona. Usa Edge (viene con Windows) o Chrome. Mientras el
servidor arranca se ve una pantalla de carga animada que cambia sola a SAMI en cuanto responde; si tarda más de
75 segundos ofrece «Reintentar» y dice dónde está la bitácora.

Para volver al navegador de siempre en una PC: `VENTANA_APP=no` en `%LOCALAPPDATA%\SAMI\sami.env` (o reinstalar
con la casilla desmarcada). En los accesos directos de otras PCs («Sólo un acceso directo»), la ventana propia
usa Edge; si no está, se crea el acceso de siempre que abre el navegador.

## 5.2 App del técnico en el celular (2.23)

**Requisitos.** SAMI abierto a la red de la planta (menú de usuario › *Otros equipos y celular*, modo «red», con
conexión cifrada) y celulares Android con Chrome conectados a la misma red (WiFi de la planta).

**Una vez por celular: certificado.** En *App del técnico: vincular celular* aparece el QR del certificado. El
técnico lo lee, descarga «SAMI-autoridad-local.crt» y lo instala en *Ajustes › Seguridad › Cifrado y credenciales ›
Instalar un certificado › Certificado de CA*. Sin este paso el navegador no guarda la app para trabajar sin red.

**Vincular.** El supervisor elige al técnico y genera el QR de vinculación: sirve **una sola vez** y vence en 10
minutos (*Configuración › App del técnico (celular)*). El técnico lo lee con la cámara; el celular queda ligado a su cuenta y
ofrece «Instalar app». Si el celular se pierde, se **desvincula** en la misma página.

**Trabajo sin red.** La app guarda en el celular las órdenes asignadas, los preventivos de los próximos 7 días y la
lista de equipos. Todo lo capturado (iniciar/terminar una orden, preventivo con mediciones y fotos, aviso de falla)
queda en *Envíos*. En cuanto el celular vuelve a la red de la planta se envía solo (también con «Enviar ahora»).
Reenviar nunca duplica. Si algo cambió mientras tanto (la orden la cerró otra persona, el equipo pide QR en sitio o
bloqueo LOTO), el envío queda como **conflicto** con el motivo, para resolverlo o descartarlo.

**Certificado nuevo en 2.23.** Al actualizar, SAMI reemplaza su certificado propio por uno firmado con la autoridad
local: las PC que ya habían aceptado el aviso del navegador lo verán una vez más.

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
| No abre / no hay red | SAMI necesita llegar a `\\servidor\Mantenimiento`; revisa que la carpeta abra en el Explorador |
| Diagnóstico | `"%LOCALAPPDATA%\Programs\SAMI\SAMI.exe" --check` muestra la base en uso y los usuarios |

## 8. Si el servidor de archivos no responde (2.10)

- SAMI prueba primero `\\servidor\...` y, si no responde, la misma carpeta por IP (`\\192.168.1.20\...`). Antes de usarla comprueba
  que sea **la misma carpeta** (archivo `sami_id`), para no escribir nunca en dos bases distintas.
- Otras direcciones se configuran en `sami.env` (`SAMI_DATA_ALTERNATES`, `SAMI_SERVER_ALIASES`) o en
  Administrar › Datos y seguridad › Conexión y pendientes.
- Si ninguna responde, SAMI arranca igual en **modo consulta** con la última copia local (se actualiza cada 10 minutos
  mientras hay conexión). Sin conexión se pueden reportar avisos y agregar evidencias a órdenes; se envían solos al volver,
  una sola vez, y sólo se marcan como enviados después de comprobar que quedaron guardados.
- Cuando el servidor vuelve, SAMI se reconecta solo.

---
SAMI es un producto de **PAGI** · Procesos, Automatización, Gestión e Innovación. No trae datos de ninguna empresa: el nombre, el logo, el dominio y la carpeta los define cada instalación.
