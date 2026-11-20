# SAMI · Manual de instalación (Windows)

## 1. ¿Qué equipo es el servidor?

SAMI se instala **una vez como Servidor** en una PC o servidor que permanezca encendido.
Las demás computadoras sólo necesitan un navegador (o el instalador en modo **Cliente**,
que crea el acceso directo).

Requisitos del servidor: Windows 10/11 o Windows Server 2016+ de 64 bits, 4 GB de RAM,
1 GB libre. No requiere Python, Docker ni MySQL.

## 2. Instalar el servidor

1. Ejecuta `SAMI_Setup_2.0.0.exe` como administrador y elige **Servidor**.
2. **Administrador local de respaldo**: usuario y contraseña (mín. 8 caracteres). Sirve para la
   primera configuración y para entrar si el dominio no responde.
3. **Puerto**: 5000 por defecto.
4. **Inicio de sesión**: deja marcada la opción *LDAP / Active Directory*. Los datos vienen
   prellenados para el dominio de la empresa:

   | Campo | Valor |
   |---|---|
   | Servidor LDAP | `ldap://Stardust.Idear.local` |
   | Base DN | `DC=Idear,DC=local` |
   | Sufijo UPN | `idear.local` |
   | Dominio NetBIOS | `IDEAR` |
   | Grupo → Administrador | `SAMI-Admins` |
   | Grupo → Supervisor | `SAMI-Supervisores` |

   Pide a TI que cree los grupos `SAMI-Admins` y `SAMI-Supervisores` en Active Directory
   (o escribe los nombres de grupos existentes). El resto de usuarios del dominio entra como **técnico**.
5. Marca **Permitir el acceso desde otras computadoras** para abrir el puerto en el firewall.

Al terminar, SAMI queda registrado como la tarea **"SAMI Servidor"** que arranca con Windows
(cuenta SYSTEM), aunque nadie inicie sesión.

## 3. Instalar en las PCs de los usuarios

Ejecuta el mismo instalador y elige **Cliente**; escribe la dirección del servidor, por ejemplo
`http://NOMBRE-DEL-SERVIDOR:5000`. Se crea el acceso directo "SAMI Mantenimiento".

Desde celulares/tabletas basta abrir esa misma dirección en el navegador (misma red Wi‑Fi).

## 4. Dónde quedan los datos

`C:\ProgramData\SAMI\`

| Archivo/carpeta | Contenido |
|---|---|
| `sami.env` | Configuración (puerto, LDAP, base de datos) |
| `sami.db` | Base de datos SQLite |
| `uploads\` | Fotos, evidencias, documentos y PDFs |
| `logs\` | Bitácoras `sami.log` y `servidor.log` |

**Respaldo**: copia periódicamente toda la carpeta `C:\ProgramData\SAMI` (con SAMI detenido,
o usa la copia de sombra de Windows). Para detener/iniciar:
`schtasks /End /TN "SAMI Servidor"` y `schtasks /Run /TN "SAMI Servidor"`.

## 5. Usar MySQL en lugar de SQLite (opcional)

Edita `sami.env`:

```
DB_ENGINE=mysql
DB_HOST=servidor-mysql
DB_PORT=3306
DB_USER=maintenance_user
DB_PASSWORD=********
DB_NAME=maintenance_db
```

Reinicia la tarea. Las tablas nuevas se crean solas; las existentes no se modifican.

## 6. Ajustar LDAP después de instalar

Edita `C:\ProgramData\SAMI\sami.env` (variables `LDAP_*`, documentadas en
`app/services/ldap_auth.py`) y reinicia la tarea. En SAMI, **Configuración → Inicio de sesión (LDAP)**
permite probar credenciales y ver qué rol recibiría un usuario.

## 7. Diagnóstico

```
"C:\Program Files\SAMI\SAMI.exe" --check
```

Muestra la base de datos en uso y el número de usuarios. Los errores quedan en
`C:\ProgramData\SAMI\logs\`.
