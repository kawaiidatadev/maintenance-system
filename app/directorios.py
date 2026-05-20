import os

# Lista de archivos a buscar/revisar para restaurar la funcionalidad de las Órdenes de Trabajo
TARGET_FILES = [
    # ============================================
    # Blueprint principal (minutas)
    # ============================================
    "app/blueprints/minutes/__init__.py",
    "app/blueprints/minutes/models.py",           # campos created_at, updated_at, meeting_date, due_date, etc.
    "app/blueprints/minutes/routes.py",           # llamadas a format_datetime en la vista y PDF
    "app/blueprints/minutes/forms.py",            # campos DateField / DateTimeField (WTForms)
    "app/blueprints/minutes/services.py",         # asignación de fechas al crear/editar tareas y minutas

    # ============================================
    # Templates del módulo de minutas
    # ============================================
    "app/templates/minutes/list.html",            # muestra created_at, meeting_date
    "app/templates/minutes/create.html",          # formulario con meeting_date
    "app/templates/minutes/view.html",            # muestra meeting_date, comentarios, due_date, created_at
    "app/templates/minutes/edit.html",            # formulario con meeting_date
    "app/templates/minutes/deleted_list.html",    # muestra deleted_at
    "app/templates/minutes/pending_tasks.html",   # muestra due_date de tareas pendientes
    "app/templates/minutes/task_edit.html",       # formulario con due_date
    "app/templates/minutes/task_history.html",    # muestra created_at de cada evento de historial
    "app/templates/minutes/_task_row.html",       # muestra due_date y progreso fechas (si existe)

    # ============================================
    # Servicios PDF (nuevos)
    # ============================================
    "app/services/minute_pdf_generator.py",       # usa format_datetime para todas las fechas en el PDF

    # ============================================
    # Archivos modificados en otros módulos
    # ============================================
    "app/__init__.py",                            # inyecta format_datetime, format_date en los templates
    "app/utils/__init__.py",                     # contiene format_datetime, localize_datetime (base para fechas)
    "app/blueprints/settings/routes.py",          # configuración de zona horaria y formatos
    "app/templates/settings/index.html",          # UI para cambiar zona horaria
    "app/services/pdf_registry.py",               # registro del generador minute_pdf (no afecta fechas directamente)
    "app/templates/base.html",                    # solo si se añaden enlaces a minutes, no afecta fechas
]
# Convertir a nombres base para búsqueda flexible
TARGET_BASENAMES = [os.path.basename(f) for f in TARGET_FILES]


def print_separator(title=""):
    print("\n" + "=" * 100)
    if title:
        print(title)
        print("=" * 100)


def find_files(start_path="."):
    found_files = []

    for root, dirs, files in os.walk(start_path):
        for file in files:
            if file in TARGET_BASENAMES:
                full_path = os.path.abspath(os.path.join(root, file))
                found_files.append(full_path)

    return found_files


def print_file_content(file_path):
    print_separator(f"ARCHIVO ENCONTRADO:\n{file_path}")

    try:
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read()

        print(content)

    except UnicodeDecodeError:
        print("⚠ No se pudo leer con UTF-8, intentando latin-1...")

        try:
            with open(file_path, "r", encoding="latin-1") as f:
                content = f.read()

            print(content)

        except Exception as e:
            print(f"❌ Error leyendo archivo: {e}")

    except Exception as e:
        print(f"❌ Error leyendo archivo: {e}")


def main():
    print_separator("BUSCANDO ARCHIVOS...")

    found_files = find_files(".")

    if not found_files:
        print("❌ No se encontraron archivos.")
        return

    print(f"✅ Se encontraron {len(found_files)} archivos.\n")

    for file_path in found_files:
        print_file_content(file_path)

    print_separator("FINALIZADO")


if __name__ == "__main__":
    main()