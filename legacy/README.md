# Legado

Archivos de versiones anteriores de SAMI que ya no forman parte del producto. Se conservan como referencia.

- `docker/`: instalación con Docker y MySQL (antes de la versión de escritorio). El instalador actual es
  `installer/sami.iss` con `build_installer.ps1`. Para migrar una base MySQL vieja usa `tools/migrate_legacy.py`.
- `scripts/`: scripts sueltos de la raíz (pruebas manuales antiguas, creación de base y migración de áreas).
  Las pruebas vigentes están en `tests/` y se corren con `pytest`.

Nada de esta carpeta se empaqueta en el instalador.
