#!/bin/bash
set -e

# ================================================================
# CONFIGURACIÓN DE COLORES PARA OUTPUT
# ================================================================
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

echo -e "${BLUE}=========================================${NC}"
echo -e "${BLUE}🚀 INICIANDO SISTEMA DE MANTENIMIENTO${NC}"
echo -e "${BLUE}=========================================${NC}"

# ================================================================
# 1. ESPERAR A QUE MYSQL ESTÉ LISTO (con timeout)
# ================================================================
echo -e "${YELLOW}⏳ Esperando a que MySQL esté disponible...${NC}"

MAX_RETRIES=30
RETRY_COUNT=0
while ! nc -z db 3306 2>/dev/null; do
    RETRY_COUNT=$((RETRY_COUNT + 1))
    if [ $RETRY_COUNT -ge $MAX_RETRIES ]; then
        echo -e "${RED}❌ Error: MySQL no está disponible después de $MAX_RETRIES intentos. Abortando.${NC}"
        exit 1
    fi
    echo "   MySQL no está listo, esperando 3 segundos... (intento $RETRY_COUNT/$MAX_RETRIES)"
    sleep 3
done
echo -e "${GREEN}✅ MySQL está listo (puerto 3306 abierto)${NC}"

# Pequeña pausa adicional para que MySQL termine de inicializar completamente
sleep 3

# ================================================================
# 2. INICIALIZAR BASE DE DATOS (CREAR TABLAS)
# ================================================================
echo -e "${BLUE}🔄 Creando/verificando tablas en la base de datos...${NC}"

python <<EOF
import sys
import traceback
try:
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
except Exception as e:
    print(f'❌ Error al crear tablas: {e}')
    traceback.print_exc()
    sys.exit(1)
EOF

if [ $? -ne 0 ]; then
    echo -e "${RED}❌ Falló la creación de tablas. Abortando.${NC}"
    exit 1
fi

# ================================================================
# 2.1 INICIALIZAR CONFIGURACIONES POR DEFECTO (después de crear tablas)
# ================================================================
echo -e "${BLUE}⚙️ Inicializando configuraciones por defecto...${NC}"

python <<EOF
import sys
import traceback
try:
    from app import create_app, db
    from app.models.setting import Setting

    app = create_app()
    with app.app_context():
        default_settings = {
            'timezone': 'America/Mexico_City',
            'date_format': '%d/%m/%Y',
            'datetime_format': '%d/%m/%Y %H:%M',
            'company_name': 'Sistema de Mantenimiento',
        }
        for key, value in default_settings.items():
            if Setting.get(key) is None:
                Setting.set(key, value)
                print(f'   ✅ Configuración {key} = {value} inicializada')
    print('✅ Configuraciones por defecto inicializadas')
except Exception as e:
    print(f'⚠️ Error al inicializar configuraciones (no crítico): {e}')
EOF

# ================================================================
# 2.5 REGISTRAR TIPOS DE PDF (después de crear tablas)
# ================================================================
echo -e "${BLUE}📄 Registrando tipos de PDF...${NC}"

python <<EOF
import sys
import traceback
try:
    from app.services.pdf_registry import register_pdf_types
    register_pdf_types()
    print('✅ Tipos de PDF registrados')
except Exception as e:
    print(f'⚠️ Error al registrar tipos de PDF (no crítico): {e}')
    # No fallamos la ejecución por esto, porque puede ser un problema de import circular
EOF

# ================================================================
# 3. INSERTAR MONEDAS ISO 4217
# ================================================================
echo -e "${BLUE}💱 Insertando monedas ISO 4217...${NC}"

python <<EOF
import sys
import traceback
try:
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
                print(f'   ✅ Moneda {c["code"]} - {c["name"]} insertada')
        db.session.commit()
        print('✅ Monedas insertadas correctamente')
except Exception as e:
    print(f'⚠️ Error al insertar monedas (no crítico): {e}')
    traceback.print_exc()
    # No fallamos, las monedas pueden insertarse después manualmente
EOF

# ================================================================
# 4. INSERTAR REGLAS DE NOTIFICACIÓN
# ================================================================
echo -e "${BLUE}🔧 Insertando reglas de notificación por defecto...${NC}"

python <<EOF
import sys
import traceback
try:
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
except Exception as e:
    print(f'⚠️ Error al insertar reglas de notificación (no crítico): {e}')
EOF

# ================================================================
# 5. CREAR USUARIO ADMIN
# ================================================================
echo -e "${BLUE}👤 Creando usuario administrador si no existe...${NC}"

python <<EOF
import sys
import traceback
try:
    from app import create_app, db
    from app.models.user import User
    from werkzeug.security import generate_password_hash

    app = create_app()
    with app.app_context():
        admin = User.query.filter_by(username='admin').first()
        if not admin:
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
except Exception as e:
    print(f'⚠️ Error al crear usuario admin (no crítico): {e}')
EOF

# ================================================================
# 6. INICIAR LA APLICACIÓN
# ================================================================
echo -e "${GREEN}=========================================${NC}"
echo -e "${GREEN}🚀 Sistema listo. Iniciando aplicación...${NC}"
echo -e "${GREEN}=========================================${NC}"

# Usamos exec para reemplazar el shell actual por el proceso de Python,
# asegurando que las señales (SIGTERM, etc.) se manejen correctamente.
exec python run.py