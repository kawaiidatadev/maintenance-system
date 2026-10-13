# migrate_areas.py
from app import create_app, db
from app.models.user import User
from app.models.areas import Area

app = create_app()

with app.app_context():
    # Obtener áreas únicas de la tabla users (ignorando NULL y vacío)
    existing_areas = db.session.query(User.area).filter(User.area.isnot(None), User.area != '').distinct().all()
    unique_areas = [area[0] for area in existing_areas if area[0]]

    print(f"📋 Áreas encontradas en usuarios: {unique_areas}")

    created_count = 0
    for area_name in unique_areas:
        existing = Area.query.filter_by(name=area_name).first()
        if not existing:
            area = Area(name=area_name, is_active=True)
            db.session.add(area)
            created_count += 1
            print(f"✅ Área creada: {area_name}")
        else:
            print(f"⚠️ Área ya existente: {area_name}")

    db.session.commit()
    print(f"📊 Resumen: {created_count} áreas creadas, {len(unique_areas)} áreas totales.")