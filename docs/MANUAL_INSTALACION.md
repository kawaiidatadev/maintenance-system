# SAMI · Manual de instalación (Windows)

## 1. Cómo funciona en la red

```
 PCs, celulares, tabletas                 Servidor SAMI (1 equipo)                 \\mercury\Mtto_Prod\SAMI
 (sólo navegador)        ── http:5000 ──▶  SAMI.exe (tarea "SAMI Servidor") ──SMB──▶  sami.db · uploads · respaldos
```

- Los usuarios **no necesitan acceso a la carpeta de red**: entran por el navegador a
  `http://<servidor>:5000`. Sólo la **cuenta del servicio** lee/escribe en `\\mercury\Mtto_Prod`.
- La base de datos la abre **un único proceso** (el servidor SAMI), por eso SQLite sobre la carpeta
  compartida es seguro: SAMI usa el modo de diario `DELETE` (no WAL) cuando detecta una ruta de red.

### Recomendación

| Escenario | Recomendación |
|---|---|
| `mercury` es un servidor Windows | Instalar SAMI **en mercury** como Servidor, con datos en `D:\Mtto_Prod\SAMI` (local, más rápido) y compartir la carpeta para respaldos. Usuarios: `http://mercury:5000`. |
| `mercury` es un NAS / sólo almacena archivos | Instalar SAMI en una PC o VM siempre encendida, datos en `\\mercury\Mtto_Prod\SAMI`, tarea con cuenta de servicio de dominio (`IDEAR\svc_sami`) con permiso de **modificar** en esa carpeta. |
| Muchos usuarios simultáneos (>40) o varias plantas | Igual que arriba pero con MySQL/MariaDB (ver §6). |

Pide a TI un nombre DNS fácil (p. ej. `sami.idear.local`) que apunte al servidor y un permiso de firewall
para el puerto 5000.

## 2. Instalar el servidor

Ejecuta `SAMI_Setup_2.x.exe` como administrador → **Servidor**:

1. **Administrador local de respaldo** (mín. 8 caracteres): para la primera configuración y por si el dominio no responde.
2. **Puerto**: 5000.
3. **Ubicación de los datos**: por defecto `\\mercury\Mtto_Prod\SAMI`. El instalador prueba que pueda escribir.
4. **Cuenta del servicio**: `IDEAR\svc_sami` y su contraseña (recomendado si los datos están en red).
   Vacío = cuenta SYSTEM (sólo sirve si TI dio permiso a la cuenta de equipo `PC$` en la carpeta).
5. **LDAP / Active Directory**: prellenado para IDEAR (`ldap://Stardust.Idear.local`, `DC=Idear,DC=local`,
   sufijo `idear.local`, dominio `IDEAR`, grupos `SAMI-Admins` y `SAMI-Supervisores`).
6. Marca **Permitir el acceso desde otras computadoras** (regla de firewall).

Queda la tarea **"SAMI Servidor"** que arranca con Windows aunque nadie inicie sesión.

## 3. Instalar en las PCs de los usuarios (opcional)

Mismo instalador → **Cliente** → dirección del servidor (`http://mercury:5000`). Sólo crea el acceso
directo. Celulares y tabletas: abrir la misma dirección en el navegador.

## 4. Dónde queda cada cosa

| Ruta | Contenido |
|---|---|
| `C:\Program Files\SAMI\` | Programa |
| `C:\ProgramData\SAMI\sami.env` | Configuración base (puerto, ruta de datos, LDAP inicial) |
| `C:\ProgramData\SAMI\logs\` | Bitácoras del servidor |
| `\\mercury\Mtto_Prod\SAMI\sami.db` | Base de datos |
| `\\mercury\Mtto_Prod\SAMI\uploads\` | Fotos, evidencias, documentos, PDFs |
| `\\mercury\Mtto_Prod\SAMI\respaldos\` | Respaldos automáticos y manuales |

## 5. Primeros pasos dentro de SAMI

Abre **Mantenimiento › Flujos de proceso › Puesta en marcha**: es una guía paso a paso (empresa, LDAP,
perfiles, equipos, grupos, LOTO, consumibles, etiquetas QR, respaldos) que marca lo que ya está listo.

Todo lo demás se ajusta en **Sistema › Centro de configuración**:
usuarios, perfiles y matriz de permisos, LDAP, sesiones y bloqueo por intentos, incidencias, preventivos,
calendario, QR, inventario, herramientas, archivos, LOTO, formato de PDF, respaldos, restablecer a cero
y bitácora de auditoría.

## 6. MySQL en lugar de SQLite (opcional)

En `C:\ProgramData\SAMI\sami.env`:

```
DB_ENGINE=mysql
DB_HOST=servidor-mysql
DB_PORT=3306
DB_USER=sami
DB_PASSWORD=********
DB_NAME=sami
```

Reinicia la tarea. Las tablas se crean solas. Los respaldos guardan una exportación completa en JSON.

## 7. Respaldos y restablecer a cero

- **Automático**: diario a la hora configurada (por defecto 02:00), con retención configurable.
- **Manual / restaurar / descargar**: Configuración › Datos › Respaldos. Restaurar exige código de un
  solo uso y tu contraseña, y antes respalda el estado actual.
- **Restablecer a cero**: Configuración › Datos › Restablecer a cero. Tres niveles (movimientos, datos
  operativos, fábrica). Requiere administrador, habilitarlo antes (se deshabilita solo tras usarlo),
  respaldo automático previo, código de un solo uso, frase de confirmación y contraseña.

## 8. Operación

```
schtasks /End /TN "SAMI Servidor"      (detener)
schtasks /Run /TN "SAMI Servidor"      (iniciar)
"C:\Program Files\SAMI\SAMI.exe" --check   (diagnóstico: BD en uso y usuarios)
```
