import os
import ast

PROJECT_ROOT = r"C:\Users\lmacias\PycharmProjects\pythonProject"

TARGET_FILES = [
    "app/notifications_helper.py",
    "app/email_dispatcher.py",
    "app/blueprints/line_stops/services.py",
    "app/blueprints/line_stops/routes.py",
    "app/models/notification_rule.py",
    "app/models/user_notification_preference.py",
    "app/blueprints/line_stops/models.py",
    "app/blueprints/line_stops/forms.py",
    "app/models/user.py",
    "app/scheduler.py"
]

TARGET_FUNCTIONS = {
    "app/notifications_helper.py": [
        "create_notification"
    ],
    "app/blueprints/line_stops/services.py": [
        "resolve_line_stop"
    ]
}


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


def print_target_functions(path, relative_path):
    source = read_file(path)

    try:
        tree = ast.parse(source)
    except Exception as e:
        print(f"❌ Error parseando AST: {e}")
        print_full_file(path)
        return

    requested_functions = TARGET_FUNCTIONS[relative_path]

    found = {}

    lines = source.splitlines()

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name in requested_functions:

                start = node.lineno - 1

                if hasattr(node, "end_lineno"):
                    end = node.end_lineno
                else:
                    end = start + 1

                found[node.name] = "\n".join(lines[start:end])

    missing = [
        fn
        for fn in requested_functions
        if fn not in found
    ]

    if missing:
        print_separator(
            f"NO SE ENCONTRARON FUNCIONES {missing}\nIMPRIMIENDO ARCHIVO COMPLETO\n{path}"
        )
        print(source)
        return

    print_separator(
        f"FUNCIONES EXTRAÍDAS\n{relative_path}"
    )

    for fn_name in requested_functions:
        print(f"\n### FUNCIÓN: {fn_name}\n")
        print(found[fn_name])


def main():

    for relative_path in TARGET_FILES:

        full_path = os.path.join(
            PROJECT_ROOT,
            *relative_path.split("/")
        )

        if not os.path.isfile(full_path):
            print(f"❌ No encontrado: {full_path}")
            continue

        if relative_path in TARGET_FUNCTIONS:
            print_target_functions(
                full_path,
                relative_path
            )
        else:
            print_full_file(full_path)


if __name__ == "__main__":
    main()