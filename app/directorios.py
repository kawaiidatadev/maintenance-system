import os
import re
from pathlib import Path
from collections import defaultdict

# =====================================================
# CONFIGURACIÓN
# =====================================================
PROJECT_ROOT = Path(r"C:\Users\lmacias\PycharmProjects\pythonProject")
APP_DIR = PROJECT_ROOT / "app"
EXCLUDED_DIRS = {"venv", "env", "Scripts", "__pycache__", ".git", "migrations"}
EXCLUDED_FILES = {"__init__.py"}


# =====================================================
# UTILIDADES
# =====================================================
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


def is_relevant_file(path: Path):
    name = path.name
    if name.startswith(".") or name in EXCLUDED_FILES:
        return False
    return path.suffix in {".py", ".html", ".htm"}


def get_file_relative(path: Path):
    return str(path.relative_to(PROJECT_ROOT))


def extract_function_info(content: str, func_name: str):
    """Extrae información de una función: parámetros y retorno."""
    pattern = rf'def\s+{func_name}\s*\(([^)]*)\)\s*->?\s*([^:]*):'
    match = re.search(pattern, content)
    if match:
        params = match.group(1).strip()
        returns = match.group(2).strip() if match.group(2) else "None"
        return params, returns
    return None, None


# =====================================================
# ANÁLISIS DE ARCHIVOS
# =====================================================
class CurrencyAnalyzer:
    def __init__(self):
        self.results = defaultdict(list)
        self.all_files = []
        self.scan_all_files()

    def scan_all_files(self):
        for dirpath, dirnames, filenames in os.walk(APP_DIR):
            dirnames[:] = [d for d in dirnames if d not in EXCLUDED_DIRS]
            for filename in filenames:
                filepath = Path(dirpath) / filename
                if is_relevant_file(filepath):
                    self.all_files.append(filepath)

    def analyze_file(self, filepath: Path):
        content = read_file_safe(filepath)
        if not content:
            return None

        relative = get_file_relative(filepath)
        is_py = filepath.suffix == ".py"
        is_html = filepath.suffix in {".html", ".htm"}

        result = {
            "path": relative,
            "type": "python" if is_py else "html",
            "classes": [],
            "functions": [],
            "currency_fields": [],
            "currency_usage": [],
            "issues": [],
            "recommendations": [],
            "snippets": [],  # Líneas relevantes
        }

        lines = content.splitlines()

        # ============================================
        # 1. Extraer CLASES
        # ============================================
        class_pattern = r'^class\s+([A-Za-z0-9_]+)\s*(?:\(([^)]*)\))?:'
        for match in re.finditer(class_pattern, content, re.MULTILINE):
            class_name = match.group(1)
            parents = match.group(2) or ""
            result["classes"].append({"name": class_name, "parents": parents})

        # ============================================
        # 2. Extraer FUNCIONES (solo Python)
        # ============================================
        if is_py:
            func_pattern = r'^def\s+([A-Za-z0-9_]+)\s*\(([^)]*)\)\s*->?\s*([^:]*):'
            for match in re.finditer(func_pattern, content, re.MULTILINE):
                func_name = match.group(1)
                params = match.group(2).strip()
                returns = match.group(3).strip() or "None"
                result["functions"].append({
                    "name": func_name,
                    "params": params,
                    "returns": returns
                })

        # ============================================
        # 3. Buscar CAMPOS MONETARIOS (Python)
        # ============================================
        if is_py:
            # Numeric fields
            for match in re.finditer(r'([a-z_]+)\s*=\s*db\.Numeric\s*\([^)]*\)', content, re.I):
                field = match.group(1)
                # Buscar si tiene comentario
                line_num = content[:match.start()].count('\n') + 1
                result["currency_fields"].append({
                    "type": "Numeric",
                    "field": field,
                    "line": line_num
                })

            # Float fields (potencialmente monetarios)
            cost_patterns = r'(cost|price|amount|downtime|equipment|repair|shipping|unit_price|total|subtotal|value)\s*=\s*db\.Float'
            for match in re.finditer(cost_patterns, content, re.I):
                field = match.group(1)
                line_num = content[:match.start()].count('\n') + 1
                result["currency_fields"].append({
                    "type": "Float (⚠️)",
                    "field": field,
                    "line": line_num
                })

        # ============================================
        # 4. Buscar USO DE MONEDA (Python y HTML)
        # ============================================
        currency_patterns = [
            ("currency_code", r'\bcurrency_code\b'),
            ("CurrencyMixin", r'CurrencyMixin'),
            ("format_amount", r'format_amount\s*\('),
            ("format_amount_for_user", r'format_amount_for_user\s*\('),
            ("format_amount_advanced", r'format_amount_advanced\s*\('),
            ("get_currency_choices", r'get_currency_choices\s*\('),
            ("SelectField.*currency", r'SelectField.*currency'),
            (".currency_code =", r'\.currency_code\s*=\s*'),
            ("MXN hardcodeado", r'["\']MXN["\']'),
            ("{:,.2f}", r'\{:\s*,\.\d+f\s*\}'),
        ]

        for label, pattern in currency_patterns:
            if re.search(pattern, content, re.I):
                # Encontrar líneas donde aparece
                for i, line in enumerate(lines, 1):
                    if re.search(pattern, line, re.I):
                        if label not in [s["label"] for s in result["currency_usage"]]:
                            result["currency_usage"].append({
                                "label": label,
                                "line": i,
                                "snippet": line.strip()[:150]
                            })
                        else:
                            # Solo agregar si no existe ya para no duplicar
                            pass

        # ============================================
        # 5. SNIPPETS relevantes (líneas con patrones)
        # ============================================
        relevant_patterns = [
            r'currency_code',
            r'currency',
            r'format_amount',
            r'MXN',
            r'Numeric',
            r'Float.*cost',
            r'SelectField',
            r'DecimalField',
        ]
        for i, line in enumerate(lines, 1):
            for pattern in relevant_patterns:
                if re.search(pattern, line, re.I):
                    if line.strip() and len(line.strip()) > 10:
                        result["snippets"].append({
                            "line": i,
                            "content": line.strip()[:200]
                        })
                    break

        # ============================================
        # 6. DETECTAR PROBLEMAS
        # ============================================
        # Campos Float con nombres de costo
        for field in result["currency_fields"]:
            if "Float" in field["type"]:
                result["issues"].append(f"Uso de Float en '{field['field']}' (línea {field['line']}) → usar Numeric(20,16)")

        # Modelos con campos monetarios sin CurrencyMixin
        if is_py and result["currency_fields"]:
            has_mixin = any("CurrencyMixin" in c["parents"] for c in result["classes"])
            if not has_mixin:
                result["issues"].append("Tiene campos monetarios pero no hereda CurrencyMixin")

        # Templates con MXN pero sin format_amount
        if is_html:
            has_format = any("format_amount" in u["label"] for u in result["currency_usage"])
            has_mxn = any("MXN" in u["label"] for u in result["currency_usage"])
            has_manual = any("{:,.2f}" in u["label"] for u in result["currency_usage"])
            if has_mxn and not has_format:
                result["issues"].append("Hardcodea 'MXN' sin usar format_amount")
            if has_manual and not has_format:
                result["issues"].append("Usa formateo manual {:,.2f} sin format_amount")

        # Formularios sin get_currency_choices
        if is_py and "Form" in str(result["classes"]):
            has_select = any("SelectField" in u["label"] for u in result["currency_usage"])
            has_choices = any("get_currency_choices" in u["label"] for u in result["currency_usage"])
            if has_select and not has_choices:
                result["issues"].append("Formulario con SelectField de moneda pero no usa get_currency_choices()")

        # ============================================
        # 7. RECOMENDACIONES
        # ============================================
        if result["issues"]:
            recs = []
            for issue in result["issues"]:
                if "Float" in issue:
                    recs.append("Reemplazar Float por Numeric(20,16)")
                if "CurrencyMixin" in issue:
                    recs.append("Heredar de CurrencyMixin")
                if "format_amount" in issue or "MXN" in issue:
                    recs.append("Usar format_amount_advanced o format_amount_for_user")
                if "get_currency_choices" in issue:
                    recs.append("Usar get_currency_choices() para cargar opciones")
            result["recommendations"] = list(set(recs))

        return result

    def run(self):
        print("=" * 120)
        print("AUDITORÍA DEL SISTEMA DE MONEDAS (VERSIÓN RESUMIDA)")
        print("=" * 120)
        print(f"Proyecto: {PROJECT_ROOT}")
        print(f"Archivos analizados: {len(self.all_files)}")
        print("=" * 120)

        # Agrupar por módulo
        modules = defaultdict(list)
        for filepath in self.all_files:
            result = self.analyze_file(filepath)
            if result:
                rel = result["path"]
                if rel.startswith("app/blueprints/"):
                    parts = rel.split("/")
                    module = parts[2] if len(parts) >= 3 else "global"
                elif rel.startswith("app/models/"):
                    module = "models"
                elif rel.startswith("app/services/"):
                    module = "services"
                elif rel.startswith("app/templates/"):
                    module = "templates"
                else:
                    module = "other"
                modules[module].append(result)

        for module, results in sorted(modules.items()):
            print("\n" + "=" * 120)
            print(f"📁 MÓDULO: {module.upper()}")
            print("=" * 120)

            for res in sorted(results, key=lambda x: x["path"]):
                print("\n" + "-" * 80)
                print(f"📄 {res['path']} ({res['type']})")
                print("-" * 80)

                # Clases
                if res["classes"]:
                    print("   📌 Clases:")
                    for cls in res["classes"]:
                        parent_info = f" ← {cls['parents']}" if cls['parents'] else ""
                        print(f"      - {cls['name']}{parent_info}")

                # Funciones
                if res["functions"]:
                    print("   📌 Funciones:")
                    for func in res["functions"][:10]:  # Limitar a 10 por legibilidad
                        print(f"      - {func['name']}({func['params']}) → {func['returns']}")
                    if len(res["functions"]) > 10:
                        print(f"      ... y {len(res['functions']) - 10} más")

                # Campos monetarios
                if res["currency_fields"]:
                    print("   💰 Campos monetarios:")
                    for field in res["currency_fields"]:
                        print(f"      - {field['type']}: {field['field']} (línea {field['line']})")

                # Uso de moneda
                if res["currency_usage"]:
                    print("   💱 Uso de moneda:")
                    for usage in res["currency_usage"]:
                        print(f"      - {usage['label']} (línea {usage['line']})")

                # Problemas
                if res["issues"]:
                    print("   ❌ Problemas:")
                    for issue in res["issues"]:
                        print(f"      - {issue}")

                # Recomendaciones
                if res["recommendations"]:
                    print("   💡 Recomendaciones:")
                    for rec in res["recommendations"]:
                        print(f"      - {rec}")

                # Snippets relevantes
                if res["snippets"] and len(res["snippets"]) <= 15:
                    print("   📝 Fragmentos relevantes:")
                    for snip in res["snippets"][:10]:
                        print(f"      L{snip['line']:4d} | {snip['content']}")
                    if len(res["snippets"]) > 10:
                        print(f"      ... y {len(res['snippets']) - 10} más")

                # Si no hay nada relevante
                if not res["classes"] and not res["functions"] and not res["currency_fields"] and not res["currency_usage"]:
                    print("   ℹ️ Sin elementos relacionados con monedas.")

        # ============================================
        # RESUMEN GLOBAL
        # ============================================
        print("\n" + "=" * 120)
        print("RESUMEN GLOBAL")
        print("=" * 120)

        problematic_files = []
        for module, results in modules.items():
            for res in results:
                if res["issues"]:
                    problematic_files.append(res["path"])

        total_files = sum(len(r) for r in modules.values())

        print(f"📊 Estadísticas:")
        print(f"   Total archivos analizados: {total_files}")
        print(f"   Archivos con problemas: {len(problematic_files)}")
        if total_files > 0:
            print(f"   Porcentaje correctos: {(total_files - len(problematic_files)) / total_files * 100:.1f}%")

        if problematic_files:
            print(f"\n📋 Archivos con problemas ({len(problematic_files)}):")
            for f in sorted(problematic_files):
                print(f"   - {f}")

        print("\n" + "=" * 120)
        print("FIN DEL REPORTE")
        print("=" * 120)


# =====================================================
# EJECUCIÓN PRINCIPAL
# =====================================================
def main():
    analyzer = CurrencyAnalyzer()
    analyzer.run()


if __name__ == "__main__":
    main()