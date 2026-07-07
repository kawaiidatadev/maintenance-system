from app import create_app, db
from app.models.user import User
from werkzeug.security import generate_password_hash

app = create_app()

with app.app_context():
    # Resetear admin
    admin = User.query.filter_by(username='admin').first()
    if admin:
        admin.password_hash = generate_password_hash('123456')
        admin.is_active = True
        print(f"✅ Contraseña de 'admin' reseteada a '123456'")
    else:
        print("⚠️ Usuario 'admin' no encontrado")

    # Resetear lmacias
    lmacias = User.query.filter_by(username='lmacias').first()
    if lmacias:
        lmacias.password_hash = generate_password_hash('123456')
        lmacias.is_active = True
        print(f"✅ Contraseña de 'lmacias' reseteada a '123456'")
    else:
        print("⚠️ Usuario 'lmacias' no encontrado")

    # Crear usuario sistema con contraseña si no existe
    sistema = User.query.filter_by(username='sistema').first()
    if sistema:
        sistema.password_hash = generate_password_hash('admin123')
        sistema.is_active = True
        sistema.email = 'sistema@local.com'
        print(f"✅ Contraseña de 'sistema' reseteada a 'admin123'")

    db.session.commit()

    # Mostrar usuarios con contraseña
    users = User.query.all()
    print("\n" + "=" * 60)
    print("USUARIOS EN EL SISTEMA:")
    print("=" * 60)
    for u in users:
        has_password = "✅" if u.password_hash else "❌"
        print(f"{u.id:<5} {u.username:<15} {u.email:<30} {has_password} {u.role:<12} {'✅' if u.is_active else '❌'}")
    print("=" * 60)
    print(f"Total: {len(users)} usuarios")
    print("\n🔥 Puedes iniciar sesión con:")
    print("  - Usuario: admin  |  Contraseña: 123456")
    print("  - Usuario: lmacias  |  Contraseña: 123456")
    print("  - Usuario: sistema  |  Contraseña: admin123")