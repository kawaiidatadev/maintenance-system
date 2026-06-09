import os

PROJECT_ROOT = r"C:\Users\lmacias\PycharmProjects\pythonProject"

TARGET_FILES = [
    # Modelo de Equipment
    "app/models/equipment.py",

    # Modelo de WorkOrder
    "app/models/work_order.py",

    # Formulario de Equipment
    "app/blueprints/equipment/forms.py",

    # Rutas de Equipment
    "app/blueprints/equipment/routes.py",

    # Templates de Equipment
    "app/templates/equipment/create.html",
    "app/templates/equipment/edit.html",

    # Modelo de Criticality (posibles ubicaciones)
    "app/models/criticality.py",
    "app/blueprints/criticality/models.py",

    # Preventive Schedule
    "app/models/preventive_schedule.py",

    # Lecturas de equipos
    "app/models/equipment_reading.py",

    # Servicios relacionados
    "app/services/equipment_service.py",

    # Dashboard
    "app/templates/dashboard.html",
    "app/blueprints/dashboard.py",
]

def print_separator(title=""):
    print("\n" + "=" * 100)
    if title:
        print(title)
        print("=" * 100)

def read_file(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    except UnicodeDecodeError:
        with open(path, "r", encoding="latin-1") as f:
            return f.read()

def print_full_file(path):
    print_separator(f"ARCHIVO COMPLETO\n{path}")
    print(read_file(path))

def main():

    print_separator("REVISIÓN DE ARCHIVOS DE EQUIPMENT / CRITICALITY / DASHBOARD")

    for relative_path in TARGET_FILES:

        full_path = os.path.join(
            PROJECT_ROOT,
            *relative_path.split("/")
        )

        if not os.path.isfile(full_path):
            print(f"❌ No encontrado: {full_path}")
            continue

        print_full_file(full_path)

if __name__ == "__main__":
    main()