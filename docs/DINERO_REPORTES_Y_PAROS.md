# Dinero, reportes informativos y módulo de Paros de línea

## 1. Cómo maneja SAMI el dinero

- Cada documento guarda su monto **en su moneda original** (servicio externo, precio de refacción,
  costo de equipo/hora de paro). Nada se reescribe.
- Para sumar o comparar, todo se lleva a la **moneda base** (Configuración › General) con la tasa
  **de la fecha del documento**:
  1. tasa directa (la más reciente ≤ fecha), 2. inversa, 3. cruzada vía moneda base,
  4. la más cercana posterior (marcada **≈ aproximada**).
- **Nunca se usa 1:1 inventado.** Si no hay tasa, el monto queda como **"sin tasa"**: no se suma y los
  totales/reportes lo muestran aparte con advertencia. (Antes, sin internet, US$1,000 se tomaban como
  $1,000 MXN y los totales mezclaban monedas.)
- Con internet, si falta una tasa el sistema la consulta y la guarda. Sin internet, se capturan en
  **Configuración › Tasas de cambio** (ej. tipo de cambio FIX de Banxico del día).
- Servicios externos guardan la tasa del día del servicio; si existía una tasa "1" ficticia de versiones
  anteriores, se ignora y se recalcula.
- Consumo de refacciones: desde esta versión cada consumo guarda precio, moneda y tasa del momento (costo
  histórico real). Los consumos antiguos se valúan con el precio actual convertido a la fecha del
  movimiento.

### Costo de una orden de trabajo (moneda base)

| Rubro | Origen |
|---|---|
| Refacciones y consumibles | consumos registrados en la OT o en su ejecución preventiva |
| Servicios externos | servicios vinculados a la OT |
| Paro | horas de paro × costo por hora del equipo |

### Órdenes de trabajo ↔ servicios externos

Desde la ficha del servicio (y desde la OT): **vincular** a una OT existente, **desvincular** (con
motivo), **convertir** en OT nueva y **revertir** la conversión (cancela la OT sólo si la creó el servicio
y no tiene avance; si tiene avance sólo se desvincula). Todo queda en el historial del servicio y en la OT.

## 2. Reportes informativos (Excel)

**Análisis y reportes › Reportes informativos (Excel)**: resumen general, costos, órdenes de trabajo,
preventivos, servicios externos, inventario y consumos, incidencias y paros.

- Varias tablas pequeñas en una hoja de **Resumen** + hojas de detalle cortas.
- Montos en moneda base con la tabla de **tasas utilizadas** y los montos **sin tasa** aparte.
- **Sólo lectura**: hojas y estructura protegidas (contraseña aleatoria no guardada) y marcado para abrir
  como sólo lectura. Pie: *"Reporte informativo · no es un formato oficial ISO"*.
- Distintos de los PDF oficiales (órdenes, minutas, paros), que siguen en *Reportes PDF*.

## 3. Paros de línea: usuarios y roles propios

- Sólo participan quienes estén en **Paros de línea › Configuración del módulo › Miembros y roles**,
  con un rol **del módulo**: Líder de línea, Supervisor de paros, Gerente de paros, Administrador del
  módulo o Consulta.
- Es **independiente** de los perfiles del sistema de mantenimiento: un supervisor de mantenimiento no es
  supervisor de paros (ni recibe sus avisos) salvo que se le agregue; ser miembro no da permisos del
  sistema. La matriz de perfiles no controla este módulo.
- Áreas y responsables también se administran dentro del módulo. Asignar como responsable a alguien que
  no es miembro lo da de alta con ese rol.
- Al actualizar, los responsables de área ya existentes se migran automáticamente como miembros.
- El administrador del sistema siempre puede configurar el módulo.
