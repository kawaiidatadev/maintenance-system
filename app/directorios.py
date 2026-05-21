import os
# Lista de archivos a buscar/revisar para completar soporte de áreas en usuarios
TARGET_FILES = [
    # ============================================
    # Modelo principal de usuarios
    # ============================================
    "app/models/user.py",                        # ✅ Ya tiene campo area

    # ============================================
    # Blueprint de Paros de Línea
    # ============================================
    "app/blueprints/line_stops/services.py",    # ✅ Ya tiene funciones de búsqueda por área/rol
    "app/blueprints/line_stops/routes.py",      # ✅ Ya valida roles y áreas

    # ============================================
    # Administración de usuarios
    # ============================================
    "app/blueprints/admin/routes.py",           # ✏️ Agregar campo area en la edición de usuarios
    "app/templates/admin/users.html",           # ✏️ Mostrar columna de área
    "app/templates/admin/edit_user.html",       # ✏️ Agregar campo area (input o select)
    "app/templates/admin/create_user.html",     # ✏️ Agregar campo area (input o select)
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