import os
import re
from pathlib import Path
from collections import defaultdict

# =====================================================
# CONFIGURACIÓN
# =====================================================
PROJECT_ROOT = Path(r"C:\Users\lmacias\PycharmProjects\pythonProject")

# Extensiones de archivos de texto
TEXT_EXTENSIONS = {
    ".py", ".html", ".htm", ".txt", ".js", ".css", ".ps1",
    ".conf", ".cfg", ".ini", ".yml", ".yaml", ".json",
    ".xml", ".md", ".csv", ".log"
}

EXCLUDED_DIRS = {
    "__pycache__", ".git", "venv", "env", "Scripts", "migrations"
}

BINARY_EXTENSIONS = {
    ".pyc", ".pyo", ".db", ".sqlite", ".sqlite3",
    ".png", ".jpg", ".jpeg", ".gif", ".ico", ".bmp",
    ".pdf", ".zip", ".tar", ".gz", ".rar", ".7z",
    ".exe", ".dll", ".so", ".dylib", ".class", ".jar"
}

# =====================================================
# UTILIDADES
# =====================================================
def is_text_file(path: Path) -> bool:
    ext = path.suffix.lower()
    return ext in TEXT_EXTENSIONS and ext not in BINARY_EXTENSIONS

def read_file_safe(path: Path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    except UnicodeDecodeError:
        try:
            with open(path, "r", encoding="latin-1") as f:
                return f.read()
        except Exception:
            return None
    except Exception:
        return None

def find_project_files(root: Path):
    files = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in EXCLUDED_DIRS]
        for filename in filenames:
            p = Path(dirpath) / filename
            if is_text_file(p):
                files.append(p)
    return files

# =====================================================
# ANÁLISIS POR MÓDULO
# =====================================================
class ModuleAnalyzer:
    def __init__(self, files):
        self.files = files
        self.modules = defaultdict(lambda: {
            'models': [],
            'forms': [],
            'routes': [],
            'templates': [],
            'pdfs': [],
            'other': []
        })
        self._classify_files()

    def _classify_files(self):
        for f in self.files:
            rel = str(f.relative_to(PROJECT_ROOT)).replace("\\", "/")
            parts = rel.split("/")
            if len(parts) < 2:
                continue
            # Identificar el módulo (blueprint) a partir de app/blueprints/<modulo>/...
            if parts[0] == "app" and parts[1] == "blueprints" and len(parts) >= 3:
                module = parts[2]  # nombre del blueprint
                # Clasificar por tipo de archivo
                if "models.py" in parts[-1]:
                    self.modules[module]['models'].append(f)
                elif "forms.py" in parts[-1]:
                    self.modules[module]['forms'].append(f)
                elif "routes.py" in parts[-1]:
                    self.modules[module]['routes'].append(f)
                elif "templates" in parts and parts[-1].endswith((".html", ".htm")):
                    self.modules[module]['templates'].append(f)
                elif "pdf_generator" in parts[-1]:
                    self.modules[module]['pdfs'].append(f)
                else:
                    self.modules[module]['other'].append(f)
            elif parts[0] == "app" and parts[1] == "services" and "pdf_generator" in parts[-1]:
                # PDFs globales (no asociados a un módulo específico)
                self.modules['global_pdfs']['pdfs'].append(f)
            elif parts[0] == "app" and parts[1] == "templates":
                # Templates globales (base, dashboard, etc.)
                self.modules['global_templates']['templates'].append(f)
            elif parts[0] == "app" and parts[1] == "models" and "currency" not in parts[-1]:
                # Modelos globales (equipment, work_order, etc.) los asignamos a módulos específicos
                # Aquí los dejamos como globales o los asociamos según el nombre
                if "equipment" in parts[-1]:
                    self.modules['equipment']['models'].append(f)
                elif "work_order" in parts[-1]:
                    self.modules['work_orders']['models'].append(f)
                elif "preventive" in parts[-1]:
                    self.modules['preventive']['models'].append(f)
                elif "line_stop" in parts[-1]:
                    self.modules['line_stops']['models'].append(f)
                elif "minute" in parts[-1]:
                    self.modules['minutes']['models'].append(f)
                else:
                    self.modules['global']['models'].append(f)
            else:
                self.modules['global']['other'].append(f)

    def analyze_module(self, module_name):
        data = self.modules.get(module_name, {})
        result = {
            'module': module_name,
            'has_currency_mixin': False,
            'has_currency_code': False,
            'has_numeric_fields': False,
            'has_select_currency': False,
            'uses_get_currency_choices': False,
            'saves_currency_code': False,
            'loads_currency_code_in_edit': False,
            'templates_use_format_amount_for_user': False,
            'templates_use_format_amount': False,
            'templates_use_manual_formatting': False,
            'pdfs_use_format_amount': False,
            'pdfs_use_manual_formatting': False,
            'missing_actions': []
        }

        # Analizar modelos
        for f in data.get('models', []):
            content = read_file_safe(f)
            if not content:
                continue
            if 'CurrencyMixin' in content:
                result['has_currency_mixin'] = True
            if re.search(r'\bcurrency_code\s*=', content, re.I):
                result['has_currency_code'] = True
            if re.search(r'Column\(.*Numeric\(20,\s*16\)', content) or re.search(r'db\.Numeric\(20,\s*16\)', content):
                result['has_numeric_fields'] = True

        # Analizar formularios
        for f in data.get('forms', []):
            content = read_file_safe(f)
            if not content:
                continue
            if 'SelectField' in content and re.search(r'\bcurrency_code\b', content):
                result['has_select_currency'] = True
            if 'get_currency_choices' in content:
                result['uses_get_currency_choices'] = True

        # Analizar rutas
        for f in data.get('routes', []):
            content = read_file_safe(f)
            if not content:
                continue
            if re.search(r'\.currency_code\s*=\s*form\.currency_code\.data', content):
                result['saves_currency_code'] = True
            if re.search(r'form\.currency_code\.data\s*=\s*.*\.currency_code', content):
                result['loads_currency_code_in_edit'] = True

        # Analizar templates
        for f in data.get('templates', []):
            content = read_file_safe(f)
            if not content:
                continue
            if 'format_amount_for_user' in content:
                result['templates_use_format_amount_for_user'] = True
            if 'format_amount(' in content and 'format_amount_for_user' not in content:
                result['templates_use_format_amount'] = True
            # Detectar formateo manual: {:,.2f}, MXN, etc.
            if re.search(r'\{:\s*,\.\d+f\s*\}', content) or re.search(r'\bMXN\b', content):
                result['templates_use_manual_formatting'] = True

        # Analizar PDFs
        for f in data.get('pdfs', []):
            content = read_file_safe(f)
            if not content:
                continue
            if 'format_amount' in content or 'format_amount_for_user' in content:
                result['pdfs_use_format_amount'] = True
            if re.search(r'\{:\s*,\.\d+f\s*\}', content) or re.search(r'\bMXN\b', content):
                result['pdfs_use_manual_formatting'] = True

        # Determinar acciones pendientes
        missing = []
        if not result['has_currency_mixin']:
            missing.append("Agregar CurrencyMixin al modelo")
        if not result['has_currency_code']:
            missing.append("Agregar columna currency_code (FK a currencies)")
        if not result['has_numeric_fields']:
            missing.append("Convertir campos Float a Numeric(20,16) (si los hay)")
        if result['has_numeric_fields'] and not result['has_currency_code']:
            missing.append("Agregar currency_code para asociar moneda a los precios")
        if not result['has_select_currency']:
            missing.append("Agregar SelectField para currency_code en formularios")
        if not result['uses_get_currency_choices']:
            missing.append("Usar get_currency_choices() para cargar opciones de moneda")
        if not result['saves_currency_code']:
            missing.append("Guardar currency_code en las rutas de creación/edición")
        if not result['loads_currency_code_in_edit']:
            missing.append("Cargar currency_code en el formulario de edición")
        if result['templates_use_manual_formatting'] or not result['templates_use_format_amount_for_user']:
            missing.append("Reemplazar formateo manual por format_amount_for_user en templates")
        if result['pdfs_use_manual_formatting'] or not result['pdfs_use_format_amount']:
            missing.append("Usar format_amount o format_amount_for_user en generadores PDF")

        result['missing_actions'] = missing
        return result

# =====================================================
# GENERADOR DE INFORME
# =====================================================
def generate_report(analyzer):
    # Obtener todos los módulos identificados
    modules = sorted(analyzer.modules.keys())
    # Excluir módulos que no son relevantes (global, etc.)
    relevant_modules = [m for m in modules if m not in ('global', 'global_pdfs', 'global_templates')]

    print("\n" + "="*110)
    print("INFORME DE AUDITORÍA PARA INTEGRACIÓN DE MONEDAS")
    print("="*110)
    print(f"Proyecto: {PROJECT_ROOT}")
    print(f"Total de módulos analizados: {len(relevant_modules)}")
    print("\n")

    for module in relevant_modules:
        result = analyzer.analyze_module(module)
        print(f"📦 MÓDULO: {module.upper()}")
        print("-" * 80)

        # Estado
        status_parts = []
        if result['has_currency_mixin']:
            status_parts.append("✅ CurrencyMixin")
        else:
            status_parts.append("❌ CurrencyMixin")
        if result['has_currency_code']:
            status_parts.append("✅ currency_code")
        else:
            status_parts.append("❌ currency_code")
        if result['has_numeric_fields']:
            status_parts.append("✅ Campos Numeric(20,16)")
        else:
            status_parts.append("⚠️ Sin campos monetarios o no son Numeric")

        if result['has_select_currency'] and result['uses_get_currency_choices']:
            status_parts.append("✅ Formulario con moneda")
        elif result['has_select_currency'] or result['uses_get_currency_choices']:
            status_parts.append("⚠️ Formulario incompleto")
        else:
            status_parts.append("❌ Formulario sin moneda")

        if result['saves_currency_code'] and result['loads_currency_code_in_edit']:
            status_parts.append("✅ Rutas OK")
        elif result['saves_currency_code'] or result['loads_currency_code_in_edit']:
            status_parts.append("⚠️ Rutas parciales")
        else:
            status_parts.append("❌ Rutas sin currency_code")

        if result['templates_use_format_amount_for_user']:
            status_parts.append("✅ Templates usan format_amount_for_user")
        elif result['templates_use_format_amount']:
            status_parts.append("⚠️ Templates usan format_amount (sin conversión)")
        else:
            status_parts.append("❌ Templates sin format_amount")

        if result['pdfs_use_format_amount']:
            status_parts.append("✅ PDFs usan format_amount")
        else:
            status_parts.append("❌ PDFs sin format_amount (o no existen)")

        print("  Estado actual:")
        for item in status_parts:
            print(f"    {item}")

        # Acciones pendientes
        if result['missing_actions']:
            print("  🛠️ Acciones pendientes:")
            for action in result['missing_actions']:
                print(f"    - {action}")
        else:
            print("  ✅ Este módulo ya está completamente integrado.")

        # Archivos encontrados
        print("  📁 Archivos relevantes:")
        for category, files in analyzer.modules[module].items():
            if files:
                print(f"    {category}:")
                for f in files:
                    rel = str(f.relative_to(PROJECT_ROOT))
                    print(f"      - {rel}")

        print("\n" + "-"*80 + "\n")

    # Sección de configuraciones globales
    print("="*110)
    print("CONFIGURACIONES GLOBALES")
    print("="*110)
    # Verificar app/__init__.py
    init_path = PROJECT_ROOT / "app" / "__init__.py"
    if init_path.exists():
        content = read_file_safe(init_path)
        if content:
            if 'format_amount_for_user' in content:
                print("✅ app/__init__.py: format_amount_for_user inyectado en context processor")
            else:
                print("❌ app/__init__.py: falta inyectar format_amount_for_user en context processor")
            if 'format_amount' in content:
                print("✅ app/__init__.py: format_amount inyectado en context processor")
            else:
                print("❌ app/__init__.py: falta inyectar format_amount en context processor")
        else:
            print("⚠️ No se pudo leer app/__init__.py")

    # Verificar currency_utils.py
    utils_path = PROJECT_ROOT / "app" / "utils" / "currency_utils.py"
    if utils_path.exists():
        content = read_file_safe(utils_path)
        if content:
            if 'format_amount_for_user' in content:
                print("✅ currency_utils.py: contiene format_amount_for_user")
            else:
                print("❌ currency_utils.py: falta format_amount_for_user")
            if 'get_currency_choices' in content:
                print("✅ currency_utils.py: contiene get_currency_choices")
            else:
                print("❌ currency_utils.py: falta get_currency_choices")
        else:
            print("⚠️ No se pudo leer currency_utils.py")

    # Verificar modelos de moneda
    currency_model = PROJECT_ROOT / "app" / "models" / "currency.py"
    if currency_model.exists():
        print("✅ app/models/currency.py: existe")
    else:
        print("❌ app/models/currency.py: falta el modelo de monedas")

    print("\n" + "="*110)
    print("FIN DEL INFORME")
    print("="*110)

# =====================================================
# EJECUCIÓN PRINCIPAL
# =====================================================
def main():
    files = find_project_files(PROJECT_ROOT)
    analyzer = ModuleAnalyzer(files)
    generate_report(analyzer)

if __name__ == "__main__":
    main()