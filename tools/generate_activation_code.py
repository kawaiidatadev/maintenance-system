#!/usr/bin/env python
"""
Generador de códigos de activación.
Uso: python generate_activation_code.py
"""
import sys
import os

# Agregar la carpeta raíz al path para poder importar 'app'
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app import create_app, db
from app.models.activation_code import ActivationCode

def main():
    app = create_app()
    with app.app_context():
        code = ActivationCode.generate(expires_days=30)
        print("\n" + "="*50)
        print(f"Código de activación generado: {code}")
        print("="*50)
        print("Entrégaselo al cliente después de confirmar el pago.")
        print("El código expirará en 30 días.\n")

if __name__ == "__main__":
    main()