# Instalar SAMI desde la USB

## Qué trae la USB

| Archivo | Para qué |
|---|---|
| `SAMI_Setup_2.8.0.exe` | Instalador. Es lo único que necesitas en cada computadora. |
| `SAMI_portable\` | El programa sin instalar, por si una computadora no permite instalar. |
| `Documentos\` | Manual de instalación y explicación del método. |
| `VERIFICAR.txt` | Huella del instalador, para comprobar que se copió bien. |

La USB **no contiene datos**: ni equipos, ni órdenes, ni usuarios, ni contraseñas.

## Primera computadora

1. Copia `SAMI_Setup_2.8.0.exe` al escritorio y ábrelo. No pide permisos de administrador.
2. Si Windows muestra «Windows protegió su PC»: **Más información › Ejecutar de todas formas**.
   Aparece porque el instalador no tiene firma digital.
3. Tipo de instalación: **Equipo de producción**.
4. Carpeta de datos: la carpeta de red compartida, por ejemplo `\\mercury\Mtto_Prod\SAMI`.
   - Si ahí **ya hay datos**, se conecta a ellos y no los modifica.
   - Si está **vacía**, crea una base nueva y te pide el usuario administrador.
5. Al terminar, abre SAMI y entra. Ve a **Inicio › Guía de implantación**.

## Las demás computadoras

Repite los pasos con **la misma carpeta de datos**. Tarda alrededor de un minuto.

## Actualizar

Pide que todos cierren SAMI e instala encima. Los datos se conservan. Si hay algo importante, crea antes un respaldo en
**Administrar › Datos y seguridad › Respaldos**.

## Sin instalar

Copia `SAMI_portable` completa a la computadora (no la ejecutes desde la USB) y abre `Abrir_SAMI.cmd`.
La primera vez pregunta la carpeta de datos, que **ya debe tener** una base creada por el instalador.

## Si algo falla

| Síntoma | Qué hacer |
|---|---|
| El puerto está ocupado | Cambia `PORT` en `%LOCALAPPDATA%\SAMI\sami.env`, por ejemplo a 5050 |
| No abre | Comprueba que la carpeta de red abre en el Explorador |
| No reconoce tu contraseña | Entra con la cuenta administradora local y revisa Administrar › Todas las configuraciones › LDAP |
| Se ve como la versión anterior | Pulsa Ctrl + F5 en el navegador |

SAMI funciona **sin internet**; sólo necesita llegar a la carpeta de red.
