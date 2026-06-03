import os

PROJECT_ROOT = r"C:\Users\lmacias\PycharmProjects\pythonProject"

TARGET_FILES = [
    "app/templates/settings/_notifications.html",
    "app/blueprints/settings.py",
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