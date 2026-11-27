# Instalar SAMI desde la USB

## Qué trae la USB

| Archivo | Para qué |
|---|---|
| `SAMI_Setup_2.9.0.exe` | Instalador. Es lo único que necesitas. |
| `SAMI_portable\` | El programa sin instalar, por si una computadora no permite instalar. |
| `Documentos\` | Manuales. |
| `VERIFICAR.txt` | Huella del instalador, para comprobar que se copió bien. |

La USB **no contiene datos**: ni equipos, ni órdenes, ni usuarios, ni contraseñas.

## Antes de empezar: ¿dónde se va a usar?

| Quiero… | Elige | Qué implica |
|---|---|---|
| Usarlo en varias computadoras **y celulares** | **Varias computadoras y celulares** (recomendado) | Se instala en **una** PC que se queda encendida y con sesión iniciada. Los demás sólo abren una dirección. |
| Usarlo en una sola PC, o que cada quien lo instale | **Sólo en esta computadora** | Cada PC lo instala y todas usan la misma carpeta de red. **No sirve para celulares.** |
| Abrir uno que ya está en otra PC | **Sólo el acceso directo** | Crea un icono. |

**¿Por qué `localhost` no abre en el celular?** Porque `localhost` significa «este mismo aparato»: en el celular se busca a
sí mismo. Desde el celular se usa la dirección de la PC, por ejemplo `https://NOMBRE-PC:5443`. La ves, con código QR, en
**Inicio › Otros equipos y celular**.

## Instalar

1. Copia `SAMI_Setup_2.9.0.exe` al escritorio y ábrelo. Elige **Sólo para mí** si no tienes contraseña de administrador.
2. Si Windows muestra «Windows protegió su PC»: **Más información › Ejecutar de todas formas** (el instalador no tiene firma).
3. **¿Dónde se va a usar?** Según la tabla de arriba.
4. **Carpeta de datos.** Si ya tiene datos de SAMI te lo avisa y pregunta si usarlos. Para empezar vacío, elige una carpeta nueva.
5. **Cuentas de la empresa.** El instalador propone el dominio al que pertenece la PC; revísalo con TI y da Siguiente.
6. Si elegiste celulares, deja marcado «Permitir que otros equipos se conecten». Windows pide permiso de administrador; si
   no lo tienes, cancélalo: SAMI queda funcionando en esa PC y el permiso se puede dar después.

## Primer inicio de sesión

No hay usuarios ni contraseñas de fábrica. **La primera persona que entre, en la PC donde se instaló, con su cuenta de
Windows, queda como administradora.** Entra tú antes de compartir la dirección. Después:

1. **Administrar › Sucesión de administradores**: nombra a otra persona administradora o a un sucesor.
2. **Inicio › Guía de implantación**: el sistema te lleva paso a paso.

Los demás entran con su cuenta de Windows y quedan como *Técnico*; el administrador cambia su perfil. Usuarios y
contraseñas se administran en la red de la empresa, nunca en SAMI.

## Abrirlo en el celular

1. Conecta el celular al **Wi‑Fi de la empresa** (con datos móviles no abre).
2. En la PC: **Inicio › Otros equipos y celular**, y escanea el código.
3. La primera vez aparece «La conexión no es privada»: es porque el certificado lo creó esa PC. Comprueba que la dirección
   sea la correcta y elige **Configuración avanzada › Continuar**. El contenido viaja cifrado.

Si no abre: la PC debe estar encendida, el Wi‑Fi debe permitir llegar a ella (las redes de invitados no) y debe existir el
permiso del cortafuegos que se muestra en esa misma pantalla.

## Actualizar

Pide que todos cierren SAMI e instala encima: se conservan datos y configuración. Antes, crea un respaldo en
**Administrar › Datos y seguridad › Respaldos**. Desde la 2.9 **ya no se puede entrar con cuentas propias de SAMI** (por
ejemplo `admin`); sólo con cuentas de red. Comprueba antes que una cuenta de red tenga el perfil Administrador.

## Sin instalar

Copia `SAMI_portable` completa a la computadora (no la ejecutes desde la USB) y abre `Abrir_SAMI.cmd`. Los datos quedan
dentro de esa carpeta, en `datos`.

## Si algo falla

| Síntoma | Qué hacer |
|---|---|
| El puerto está ocupado | Cambia `PORT` en `%LOCALAPPDATA%\SAMI\sami.env`, por ejemplo a 5050 |
| «No se pudo contactar al servidor de dominio» | La PC debe estar en la red de la empresa (o VPN) |
| Alguien cambió LDAP y ya nadie entra | `"%LOCALAPPDATA%\Programs\SAMI\SAMI.exe" --restaurar-acceso` |
| Ya no queda ningún administrador | El sucesor entra y asume. Último recurso: `SAMI.exe --heredar usuario` |
| Se ve como la versión anterior | Ctrl + F5 en el navegador |

SAMI funciona **sin internet**; sólo necesita la red de la empresa.
