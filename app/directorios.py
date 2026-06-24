import os
import re
from pathlib import Path

# =====================================================
# CONFIGURACIÓN
# =====================================================
PROJECT_ROOT = Path(r"C:\Users\lmacias\PycharmProjects\pythonProject")

# =====================================================
# ARCHIVOS A REVISAR
# =====================================================
TARGET_FILES = [
    # Modelos
    "app/models/notification.py",
    "app/models/notification_rule.py",
    "app/models/areas.py",
    "app/models/user.py",
    "app/models/user_notification_preference.py",

    # Core
    "app/notifications_helper.py",
    "app/email_dispatcher.py",

    # Line Stops
    "app/blueprints/line_stops/alert_evaluator.py",
    "app/blueprints/line_stops/forms.py",
    "app/blueprints/line_stops/models.py",
    "app/blueprints/line_stops/routes.py",
    "app/blueprints/line_stops/services.py",

    # Scheduler
    "app/scheduler.py",
    "app/services/line_stop_alerts.py",

    # Settings
    "app/blueprints/settings.py",

    # Templates
    "app/templates/line_stops/alerts/create.html",
    "app/templates/line_stops/alerts/edit.html",
    "app/templates/line_stops/alerts/list.html",
]


# =====================================================
# UTILIDADES
# =====================================================
def read_file_safe(path: Path):
    """Lee un archivo de forma segura, manejando codificaciones."""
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


# =====================================================
# REPORTE
# =====================================================
def print_alert_report():
    """Genera un reporte detallado de todos los archivos del sistema de alertas."""

    print("=" * 120)
    print("AUDITORÍA DEL SISTEMA DE ALERTAS Y NOTIFICACIONES")
    print("=" * 120)
    print(f"Proyecto: {PROJECT_ROOT}")
    print(f"Archivos a revisar: {len(TARGET_FILES)}")
    print("=" * 120)

    for relative in TARGET_FILES:
        path = PROJECT_ROOT / relative

        print("\n" + "-" * 120)
        print(f"📁 {relative}")
        print("-" * 120)

        if not path.exists():
            print("❌ ARCHIVO NO ENCONTRADO")
            continue

        print("✅ Archivo existe")

        content = read_file_safe(path)
        if not content:
            print("⚠️ No se pudo leer el contenido del archivo.")
            continue

        lines = content.splitlines()
        print(f"📊 Líneas: {len(lines)}")

        # ============================================
        # 1. CLASES
        # ============================================
        classes = re.findall(r'^class\s+([A-Za-z0-9_]+)', content, re.MULTILINE)
        if classes:
            print("\n📌 CLASES:")
            for c in classes:
                print(f"   - {c}")
        else:
            print("\n📌 CLASES: Ninguna encontrada")

        # ============================================
        # 2. FUNCIONES
        # ============================================
        funcs = re.findall(r'^def\s+([A-Za-z0-9_]+)', content, re.MULTILINE)
        if funcs:
            print("\n📌 FUNCIONES:")
            for f in funcs[:20]:  # Limitar a 20
                print(f"   - {f}")
            if len(funcs) > 20:
                print(f"   ... y {len(funcs) - 20} más")
        else:
            print("\n📌 FUNCIONES: Ninguna encontrada")

        # ============================================
        # 3. COLUMNAS SQLALCHEMY
        # ============================================
        if ".py" in relative:
            cols = re.findall(
                r'([A-Za-z_]+)\s*=\s*db\.Column\((.*?)\)',
                content,
                re.DOTALL
            )
            if cols:
                print("\n📌 COLUMNAS DE BASE DE DATOS:")
                for name, col in cols:
                    # Limpiar la definición para mostrarla más legible
                    col_clean = col.split(',')[0].strip()
                    if col_clean.startswith('db.'):
                        col_clean = col_clean[3:]
                    print(f"   - {name}: {col_clean}")
            else:
                print("\n📌 COLUMNAS: No se encontraron definiciones de columnas")

        # ============================================
        # 4. PALABRAS CLAVE
        # ============================================
        keywords = [
            "Notification",
            "NotificationRule",
            "LineStopAlert",
            "CustomAlert",
            "target_roles",
            "recipient_config",
            "area_id",
            "threshold",
            "event_type",
            "send_email",
            "scheduler",
            "create_notification",
            "get_recipients",
            "AreaResponsible",
            "user_notification_preference",
            "evaluate_alerts",
            "check_alerts",
            "run_all_line_stop_alerts"
        ]

        found_keywords = []
        for k in keywords:
            if k.lower() in content.lower():
                found_keywords.append(k)

        print("\n📌 PALABRAS CLAVE ENCONTRADAS:")
        if found_keywords:
            # Agrupar por tipo
            models = [k for k in found_keywords if
                      k in ["Notification", "NotificationRule", "LineStopAlert", "CustomAlert", "AreaResponsible"]]
            fields = [k for k in found_keywords if
                      k in ["target_roles", "recipient_config", "area_id", "threshold", "event_type"]]
            functions = [k for k in found_keywords if
                         k in ["send_email", "create_notification", "get_recipients", "evaluate_alerts", "check_alerts",
                               "run_all_line_stop_alerts"]]
            others = [k for k in found_keywords if k not in models + fields + functions]

            if models:
                print(f"   Modelos: {', '.join(models)}")
            if fields:
                print(f"   Campos: {', '.join(fields)}")
            if functions:
                print(f"   Funciones: {', '.join(functions)}")
            if others:
                print(f"   Otros: {', '.join(others)}")
        else:
            print("   Ninguna palabra clave relevante encontrada.")

        # ============================================
        # 5. VISTA PREVIA (primeras 40 líneas)
        # ============================================
        print("\n📌 VISTA PREVIA (primeras 40 líneas):")
        print("-" * 60)
        preview_lines = lines[:40]
        for i, line in enumerate(preview_lines, 1):
            # Mostrar líneas con indentación y número
            indent = " " * 4
            line_display = line[:120] + "..." if len(line) > 120 else line
            print(f"{indent}{i:3d} | {line_display}")
        if len(lines) > 40:
            print(f"{indent}... y {len(lines) - 40} líneas más")

        # ============================================
        # 6. DETECCIÓN DE POSIBLES PROBLEMAS
        # ============================================
        print("\n📌 POSIBLES PROBLEMAS DETECTADOS:")
        issues = []

        # Buscar referencias a area_id
        if "area_id" not in content.lower() and ".py" in relative:
            if "alert" in relative.lower() or "notification" in relative.lower():
                issues.append("⚠️ No se encontró 'area_id' en el archivo")

        # Buscar target_roles
        if "target_roles" not in content.lower() and ".py" in relative:
            if "notification" in relative.lower() or "alert" in relative.lower():
                issues.append("⚠️ No se encontró 'target_roles' en el archivo")

        # Buscar create_notification
        if "create_notification" not in content.lower():
            if "scheduler" in relative.lower() or "alert" in relative.lower():
                issues.append("⚠️ No se encontró 'create_notification' (puede que las alertas no se estén creando)")

        if issues:
            for issue in issues:
                print(f"   {issue}")
        else:
            print("   ✅ No se detectaron problemas evidentes.")

        print("-" * 120)

    # ============================================
    # RESUMEN FINAL
    # ============================================
    print("\n" + "=" * 120)
    print("RESUMEN DEL ANÁLISIS")
    print("=" * 120)
    print(f"Total de archivos revisados: {len(TARGET_FILES)}")

    # Contar archivos existentes
    existing = sum(1 for f in TARGET_FILES if (PROJECT_ROOT / f).exists())
    print(f"Archivos existentes: {existing}")
    print(f"Archivos faltantes: {len(TARGET_FILES) - existing}")

    print("\n" + "=" * 120)
    print("FIN DEL REPORTE")
    print("=" * 120)


# =====================================================
# EJECUCIÓN PRINCIPAL
# =====================================================
def main():
    print_alert_report()


if __name__ == "__main__":
    main()