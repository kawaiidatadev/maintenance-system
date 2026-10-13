#!/usr/bin/env python
"""
Resetea la licencia a modo gratuito para pruebas.
Ejecutar: python reset_license.py
"""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app import create_app, db
from app.models.license_limit import LicenseLimit

app = create_app()

with app.app_context():
    # Resetear todos los límites
    limits = LicenseLimit.query.all()
    for limit in limits:
        if limit.limit_type == 'work_orders':
            limit.max_records = 50
        elif limit.limit_type == 'equipment':
            limit.max_records = 20
        elif limit.limit_type == 'spare_parts':
            limit.max_records = 100
        elif limit.limit_type == 'preventive_groups':
            limit.max_records = 10
        elif limit.limit_type == 'users':
            limit.max_records = 5
        limit.current_count = 0

    db.session.commit()
    print("✅ Licencia reseteda a modo GRATUITO")
    print("   - Órdenes: 50 máx")
    print("   - Equipos: 20 máx")
    print("   - Refacciones: 100 máx")