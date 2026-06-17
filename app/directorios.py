import os

PROJECT_ROOT = r"C:\Users\lmacias\PycharmProjects\pythonProject"

# Extensiones consideradas de texto (ajusta según necesites)
TEXT_EXTENSIONS = {
    '.py', '.html', '.htm', '.txt', '.js', '.css', '.ps1',
    '.conf', '.cfg', '.ini', '.yml', '.yaml', '.json',
    '.xml', '.md', '.csv', '.log'
}

# Directorios a excluir (no se recorrerán)
EXCLUDED_DIRS = {
    '__pycache__', '.git', 'venv', 'env', 'Scripts',
    'migrations'   # si quieres incluir migraciones, elimínalo
}

# Extensiones de archivos binarios a omitir (aunque caigan dentro de los directorios)
BINARY_EXTENSIONS = {
    '.pyc', '.pyo', '.db', '.sqlite', '.sqlite3',
    '.png', '.jpg', '.jpeg', '.gif', '.ico', '.bmp',
    '.pdf', '.zip', '.tar', '.gz', '.rar', '.7z',
    '.exe', '.dll', '.so', '.dylib', '.class', '.jar'
}

def print_separator(title=""):
    print("\n" + "=" * 100)
    if title:
        print(title)
        print("=" * 100)

def read_file_safe(path):
    """Intenta leer el archivo como texto, devuelve el contenido o None si falla."""
    # Primero, intentamos con UTF-8
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    except UnicodeDecodeError:
        # Si falla, intentamos con latin-1 (que nunca lanza error)
        try:
            with open(path, "r", encoding="latin-1") as f:
                return f.read()
        except Exception:
            return None
    except Exception:
        return None

def print_full_file(path):
    contenido = read_file_safe(path)
    if contenido is None:
        print(f"⚠️  No se pudo leer como texto: {path}")
        return
    print_separator(f"ARCHIVO COMPLETO\n{path}")
    # Imprimimos el contenido, reemplazando caracteres problemáticos (por si acaso)
    print(contenido.encode('utf-8', errors='replace').decode('utf-8'))

def find_email_brevo_files(root_dir):
    """Recorre root_dir y devuelve rutas de archivos de texto cuyo nombre o ruta contenga 'email' o 'brevo'."""
    matches = []
    for dirpath, dirnames, filenames in os.walk(root_dir):
        # Excluir directorios no deseados (modificamos la lista in-place)
        dirnames[:] = [d for d in dirnames if d not in EXCLUDED_DIRS]

        for filename in filenames:
            # Obtener extensión del archivo
            ext = os.path.splitext(filename)[1].lower()
            # Saltar si es binario o no es texto
            if ext in BINARY_EXTENSIONS or ext not in TEXT_EXTENSIONS:
                continue

            full_path = os.path.join(dirpath, filename)
            lower_path = full_path.lower()
            if 'email' in lower_path or 'brevo' in lower_path:
                matches.append(full_path)
    return matches

def main():
    print_separator("REVISIÓN DE ARCHIVOS RELACIONADOS CON CORREOS Y BREVO")

    email_files = find_email_brevo_files(PROJECT_ROOT)

    if not email_files:
        print("No se encontraron archivos relacionados con 'email' o 'brevo'.")
        return

    for file_path in email_files:
        if os.path.isfile(file_path):
            print_full_file(file_path)
        else:
            print(f"❌ No es un archivo válido: {file_path}")

if __name__ == "__main__":
    main()