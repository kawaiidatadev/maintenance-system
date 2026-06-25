#!/bin/bash
set -e

echo "========================================="
echo "🚀 INICIANDO SISTEMA DE MANTENIMIENTO"
echo "========================================="

# ============================================
# 1. ESPERAR A QUE MYSQL ESTÉ LISTO
# ============================================
echo "⏳ Esperando a que MySQL esté disponible..."

while ! nc -z db 3306 2>/dev/null; do
    echo "   MySQL no está listo, esperando 3 segundos..."
    sleep 3
done
echo "✅ MySQL está listo (puerto 3306 abierto)"

sleep 5

# ============================================
# 2. INICIALIZAR BASE DE DATOS (CREAR TABLAS)
# ============================================
echo "🔄 Creando/verificando tablas en la base de datos..."
python -c "
from app import create_app, db
from app.models.user import User
from app.models.equipment import Equipment
from app.models.work_order import WorkOrder
from app.models.attachment import Attachment
from app.models.notification import Notification
from app.models.notification_rule import NotificationRule
from app.models.user_notification_preference import UserNotificationPreference
from app.models.user_email_override import UserEmailOverride
from app.models.system import System
from app.models.setting import Setting
from app.models.currency import Currency
from app.models.equipment_reading import EquipmentReading
from app.models.license_limit import LicenseLimit
from app.models.activation_code import ActivationCode
from app.models.pdf_template import PDFTemplate
from app.models.pdf_template_config import PDFTemplateConfig
from app.models.work_order_report import WorkOrderReport
from app.models.report_config import ReportConfig
from app.models.report_template import ReportTemplate

app = create_app()
with app.app_context():
    db.create_all()
    print('✅ Tablas creadas/verificadas exitosamente')
"

# ============================================
# 2.5 REGISTRAR TIPOS DE PDF (después de crear tablas)
# ============================================
echo "📄 Registrando tipos de PDF..."
python -c "
from app.services.pdf_registry import register_pdf_types
register_pdf_types()
print('✅ Tipos de PDF registrados')
"

# ============================================
# 3. INSERTAR MONEDAS ISO 4217
# ============================================
echo "💱 Insertando monedas ISO 4217..."
python -c "
from app import create_app, db
from app.models.currency import Currency

app = create_app()
with app.app_context():
    currencies_data = [
        {'code': 'MXN', 'name': 'Peso mexicano', 'symbol': '$', 'decimal_places': 2, 'decimal_separator': '.', 'thousands_separator': ','},
        {'code': 'USD', 'name': 'Dólar estadounidense', 'symbol': 'US$', 'decimal_places': 2, 'decimal_separator': '.', 'thousands_separator': ','},
        {'code': 'EUR', 'name': 'Euro', 'symbol': '€', 'decimal_places': 2, 'decimal_separator': '.', 'thousands_separator': ','},
        {'code': 'CAD', 'name': 'Dólar canadiense', 'symbol': 'CA$', 'decimal_places': 2, 'decimal_separator': '.', 'thousands_separator': ','},
        {'code': 'GBP', 'name': 'Libra esterlina', 'symbol': '£', 'decimal_places': 2, 'decimal_separator': '.', 'thousands_separator': ','},
        {'code': 'JPY', 'name': 'Yen japonés', 'symbol': '¥', 'decimal_places': 0, 'decimal_separator': '.', 'thousands_separator': ','},
        {'code': 'BRL', 'name': 'Real brasileño', 'symbol': 'R$', 'decimal_places': 2, 'decimal_separator': ',', 'thousands_separator': '.'},
        {'code': 'ARS', 'name': 'Peso argentino', 'symbol': '$', 'decimal_places': 2, 'decimal_separator': ',', 'thousands_separator': '.'},
        {'code': 'CLP', 'name': 'Peso chileno', 'symbol': '$', 'decimal_places': 0, 'decimal_separator': '.', 'thousands_separator': ','},
        {'code': 'COP', 'name': 'Peso colombiano', 'symbol': '$', 'decimal_places': 2, 'decimal_separator': ',', 'thousands_separator': '.'},
        {'code': 'PEN', 'name': 'Sol peruano', 'symbol': 'S/', 'decimal_places': 2, 'decimal_separator': '.', 'thousands_separator': ','},
        {'code': 'CHF', 'name': 'Franco suizo', 'symbol': 'CHF', 'decimal_places': 2, 'decimal_separator': '.', 'thousands_separator': "'"},
        {'code': 'CNY', 'name': 'Yuan chino', 'symbol': '¥', 'decimal_places': 2, 'decimal_separator': '.', 'thousands_separator': ','},
        {'code': 'INR', 'name': 'Rupia india', 'symbol': '₹', 'decimal_places': 2, 'decimal_separator': '.', 'thousands_separator': ','},
        {'code': 'KRW', 'name': 'Won surcoreano', 'symbol': '₩', 'decimal_places': 0, 'decimal_separator': '.', 'thousands_separator': ','},
        {'code': 'AUD', 'name': 'Dólar australiano', 'symbol': 'AU$', 'decimal_places': 2, 'decimal_separator': '.', 'thousands_separator': ','},
        {'code': 'NZD', 'name': 'Dólar neozelandés', 'symbol': 'NZ$', 'decimal_places': 2, 'decimal_separator': '.', 'thousands_separator': ','},
        {'code': 'ZAR', 'name': 'Rand sudafricano', 'symbol': 'R', 'decimal_places': 2, 'decimal_separator': '.', 'thousands_separator': ','},
    ]
    for c in currencies_data:
        if not Currency.query.filter_by(code=c['code']).first():
            currency = Currency(**c, is_active=True)
            db.session.add(currency)
            print(f'   ✅ Moneda {c[\"code\"]} - {c[\"name\"]} insertada')
    db.session.commit()
    print('✅ Monedas insertadas correctamente')
"

# ============================================
# 4. INSERTAR REGLAS DE NOTIFICACIÓN
# ============================================
echo "🔧 Insertando reglas de notificación por defecto..."
python -c "
from app import create_app, db
from app.models.notification_rule import NotificationRule

app = create_app()
with app.app_context():
    rules_data = [
        ('OT asignada', 'Cuando se asigna una orden de trabajo a un técnico', 'work_order_assigned', 0, None, None, None, None, True),
        ('OT completada', 'Cuando una orden de trabajo se marca como completada', 'work_order_completed', 0, None, None, None, None, True),
        ('OT vencida (7 días sin iniciar)', 'Una orden lleva más de 7 días en estado "asignada" sin iniciarse', 'work_order_overdue', 24, 2, 'supervisor', 7, 'days', True),
        ('Equipo crítico con vida útil restante baja', 'Vida restante < 10% de la estimada', 'equipment_life_critical', 168, None, None, 10, 'percent', True),
        ('Mantenimiento preventivo próximo', 'Faltan 5 días para el mantenimiento preventivo programado', 'preventive_due_soon', 24, None, None, 5, 'days', True)
    ]
    for name, desc, event_type, throttle, esc_hours, esc_role, threshold, unit, custom in rules_data:
        if not NotificationRule.query.filter_by(event_type=event_type).first():
            rule = NotificationRule(
                name=name,
                description=desc,
                event_type=event_type,
                throttling_hours=throttle,
                escalation_hours=esc_hours,
                escalation_target_role=esc_role,
                threshold_value=threshold,
                threshold_unit=unit,
                is_customizable=custom,
                is_active=True
            )
            db.session.add(rule)
    db.session.commit()
    print('✅ Reglas de notificación insertadas')
"

# ============================================
# 5. CREAR USUARIO ADMIN
# ============================================
echo "👤 Creando usuario administrador si no existe..."
python -c "
from app import create_app, db
from app.models.user import User
from werkzeug.security import generate_password_hash

app = create_app()
with app.app_context():
    if not User.query.filter_by(username='admin').first():
        admin = User(
            username='admin',
            email='admin@example.com',
            password_hash=generate_password_hash('admin123'),
            role='admin',
            is_active=True
        )
        db.session.add(admin)
        db.session.commit()
        print('✅ Usuario admin creado: admin/admin123')
    else:
        print('ℹ️ Usuario admin ya existe')
"

# ============================================
# 6. INICIAR LA APLICACIÓN
# ============================================
echo "========================================="
echo "🚀 Sistema listo. Iniciando aplicación..."
echo "========================================="
exec python run.py