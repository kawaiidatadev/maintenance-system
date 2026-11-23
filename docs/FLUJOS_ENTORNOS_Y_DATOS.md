# Flujos de trabajo (tipo SAP), entornos y datos iniciales

## 1. Flujos de trabajo y aprobaciones

**Mantenimiento › Aprobaciones**

- **Estatus de sistema tipo SAP** en cada documento:
  - OT correctiva: `CRTD` (creada, pendiente de liberar) → `REL` (liberada) → `INPR` (en ejecución) →
    `TECO` (cierre técnico) → `CLSD` (cerrada) / `CNCL`.
  - Aviso (incidencia): `OSNO` → `NOPR` → `ORAS` (orden asignada) → `NOCO`.
  - Servicio externo: `CRTD` → `APRB` → `INPR` → `TECO` (`DLFL` si se borra).
  - Estatus de usuario: `PEND.APROB`, `RECHAZ`, `APROB`.
- **Estrategias de liberación** (Aprobaciones › Estrategias): por tipo de documento con condiciones
  (monto mínimo en moneda base, prioridad, criticidad del equipo, tipo de OT) y **niveles** de aprobación
  por perfil o usuario, firmas requeridas por nivel, delegación y días para escalar.
- Mientras un documento está `PEND.APROB` no se puede iniciar la OT ni finalizar/convertir el servicio.
- **Mi bandeja de aprobación**: aprobar (también varios a la vez) o rechazar con motivo obligatorio.
  Todo queda en el historial del documento y en la auditoría. Los niveles vencidos se escalan solos.
- Vienen dos estrategias de ejemplo **desactivadas** (servicio externo ≥ $20,000 MXN en dos niveles; OT
  de prioridad alta en un nivel). Actívalas o ajústalas a tus montos.

## 2. Entornos: Producción, Pruebas y Capacitación

Cada entorno es una base de datos **independiente** (con sus archivos y respaldos):

| Entorno | Carpeta de datos | Dirección |
|---|---|---|
| Producción | `\\mercury\Mtto_Prod\SAMI` | `http://localhost:5000` |
| Pruebas | `\\mercury\Mtto_Prod\SAMI_Pruebas` | `http://localhost:5001` |
| Capacitación | `\\mercury\Mtto_Prod\SAMI_Capacitacion` | `http://localhost:5002` |

- Selector en la barra superior; fuera de Producción aparece una **franja de color** ("PRUEBAS — los
  datos no son reales") y el entorno se indica en el login y en la pestaña.
- **Configuración › Entornos y bases de datos**: estado de cada entorno, abrir, **copiar los datos de
  Producción** hacia Pruebas o Capacitación (con respaldo previo del destino) y restablecer un entorno.
  Nunca se copia hacia Producción.
- LDAP y la clave secreta son comunes a los tres entornos.

## 3. Datos del sistema anterior

El instalador incluye los datos reales del sistema anterior (base MySQL de Docker, actualizada al
25/08/2026), convertidos a la estructura actual con `tools/migrate_legacy.py`:

- 605 registros en 61 tablas (36 OTs, 30 equipos, 16 grupos preventivos, inventario, servicios externos,
  usuarios `admin`, `lmacias`, `samaton`), 225 archivos.
- Los 26 reportes PDF de OT que ya no existían se **regeneraron**; 23 adjuntos subidos a mano no se
  encontraron en ninguna parte y quedan marcados "[archivo no disponible desde el sistema anterior]".
- Sólo se cargan en la **primera** instalación, cuando la carpeta de datos está vacía (casilla "Cargar los
  datos reales del sistema anterior"). Nunca sobrescriben una base existente.
- La cuenta de administrador capturada en el instalador también queda disponible.
- Estos datos **no** se versionan en git (viven en `_build/seed`, excluido).

Para regenerar la semilla (si el sistema anterior recibió más datos):

```
python tools/migrate_legacy.py --env-file <ruta>\.env.docker --host 127.0.0.1 --port 3307 ^
  --uploads <ruta>\static_uploads --uploads <ruta>\app\static\uploads --out _build\seed
```

## 4. Tema claro / oscuro

Selector en la barra superior (Claro, Oscuro, Automático = según Windows). La preferencia se guarda por
navegador. Se corrigió además el menú lateral, que era ilegible en tema claro en pantallas anchas.
