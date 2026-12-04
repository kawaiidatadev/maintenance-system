import sys

# Los mensajes de consola usan emojis/acentos: en Windows (cp1252) un print podía
# tumbar la aplicación. Forzamos UTF-8 tolerante en stdout/stderr si existen.
for _stream in (sys.stdout, sys.stderr):
    try:
        if _stream is not None and hasattr(_stream, 'reconfigure'):
            _stream.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

from flask import Flask, redirect, url_for, send_from_directory
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from flask_login import LoginManager, current_user
from sqlalchemy import event
from sqlalchemy.engine import Engine
import logging
from logging.handlers import RotatingFileHandler
import os
import json

# Inicializar extensiones (fuera de la función)
db = SQLAlchemy()
migrate = Migrate()
login_manager = LoginManager()


@event.listens_for(Engine, 'connect')
def _sqlite_pragmas(dbapi_connection, connection_record):
    """Integridad referencial y concurrencia razonable en SQLite."""
    module = type(dbapi_connection).__module__
    if 'sqlite' not in module:
        return
    cursor = dbapi_connection.cursor()
    # SAMI_SQLITE_FK=0 sólo durante migraciones masivas (orden de carga libre)
    cursor.execute('PRAGMA foreign_keys=' + ('OFF' if os.environ.get('SAMI_SQLITE_FK') == '0' else 'ON'))
    # WAL sólo en disco local; en carpeta de red (\\servidor\...) se usa DELETE (ver config.py)
    journal = os.environ.get('SAMI_SQLITE_JOURNAL', 'WAL').upper()
    cursor.execute(f"PRAGMA journal_mode={'WAL' if journal == 'WAL' else 'DELETE'}")
    cursor.execute('PRAGMA busy_timeout=30000')
    cursor.execute('PRAGMA synchronous=NORMAL')
    cursor.close()


class SamiFlask(Flask):
    """Sirve /static/uploads/* desde UPLOAD_FOLDER (escribible) en lugar del paquete."""

    def send_static_file(self, filename):
        normalized = filename.replace('\\', '/')
        if normalized.startswith('uploads/'):
            return send_from_directory(self.config['UPLOAD_FOLDER'], normalized[len('uploads/'):])
        return super().send_static_file(filename)


def _configure_logging(app):
    log_dir = app.config.get('LOG_FOLDER')
    if not log_dir or app.testing:
        return
    try:
        os.makedirs(log_dir, exist_ok=True)
        handler = RotatingFileHandler(os.path.join(log_dir, 'sami.log'), maxBytes=2_000_000,
                                      backupCount=5, encoding='utf-8')
        handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s [%(name)s] %(message)s'))
        handler.setLevel(logging.INFO)
        app.logger.addHandler(handler)
        app.logger.setLevel(logging.INFO)
    except OSError:
        pass


def create_app(config_class=None):
    app = SamiFlask(__name__)
    print("Sistema de Asistencia al Mantenimiento Industrial (SAMI)")
    # Configurar la aplicación usando la clase pasada o por defecto
    if config_class:
        app.config.from_object(config_class)
    else:
        from config import config
        env = os.environ.get('FLASK_ENV', 'development')
        app.config.from_object(config.get(env, config['default']))

    _configure_logging(app)
    if app.config.get('DATA_OFFLINE'):
        from app.core import offline
        with app.app_context():
            import config as _cfg0
            work = offline.prepare_working_copy() if _cfg0.SAMI_ENV == 'produccion' else None
        app.config['DATA_MIRROR'] = bool(work)
        os.makedirs(app.config['DATA_DIR'], exist_ok=True)
        app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + work.replace('\\', '/') if work else 'sqlite://'
        app.config['SCHEDULER_ENABLED'] = False
    try:
        os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    except OSError as exc:
        # La carpeta de datos no respondió: se arranca igual; offline.watch la vigila
        app.logger.error('No se pudo preparar %s: %s', app.config['UPLOAD_FOLDER'], exc)
    import config as _cfg
    if not app.testing and not app.config.get('DATA_OFFLINE') and _cfg.DATA_IS_NETWORK:
        import data_paths
        data_paths.ensure_identity(_cfg.BASE_DATA_DIR, _cfg.LOCAL_DIR, _cfg.DATA_PRIMARY)

    @app.context_processor
    def license_context():
        from app.services.license_service import LicenseService

        # Datos de licencia del sistema (límites)
        license_data = {
            'license_is_unlimited': LicenseService.is_unlimited(),
            'remaining_work_orders': LicenseService.get_remaining('work_orders'),
            'remaining_equipment': LicenseService.get_remaining('equipment'),
            'remaining_spare_parts': LicenseService.get_remaining('spare_parts'),
            'remaining_preventive_groups': LicenseService.get_remaining('preventive_groups'),
            'remaining_users': LicenseService.get_remaining('users'),
            'work_orders_percent': LicenseService.get_usage_percent('work_orders'),
            'equipment_percent': LicenseService.get_usage_percent('equipment'),
        }

        # Datos de licencia del usuario actual
        if current_user and current_user.is_authenticated:
            license_data.update({
                'user_license_type': current_user.license_type,
                'user_license_status': current_user.license_status,
                'user_license_days_left': current_user.license_days_left,
                'user_license_is_expired': current_user.license_is_expired,
                'user_license_is_warning': current_user.license_is_warning,
                'user_license_expires_at': current_user.license_formatted_expiry,
                'user_has_unlimited': current_user.has_unlimited_license,
                'user_license_expires_at_raw': current_user.license_expires_at,
            })
        else:
            license_data.update({
                'user_license_type': 'free',
                'user_license_status': 'free',
                'user_license_days_left': None,
                'user_license_is_expired': False,
                'user_license_is_warning': False,
                'user_license_expires_at': None,
                'user_has_unlimited': False,
                'user_license_expires_at_raw': None,
            })

        return license_data

    # ============================================
    # AGREGAR CABECERAS PARA EVITAR CACHÉ DEL NAVEGADOR
    # ============================================
    @app.after_request
    def add_no_cache_headers(response):
        """Evita que el navegador almacene en caché páginas dinámicas."""
        response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, post-check=0, pre-check=0, max-age=0'
        response.headers['Pragma'] = 'no-cache'
        response.headers['Expires'] = '0'
        return response

    # Inicializar extensiones con la app
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)

    login_manager.login_view = 'auth.login'
    login_manager.login_message = 'Por favor, inicia sesión para acceder'

    # Importar modelos (después de db)
    from app.models import User

    @login_manager.user_loader
    def load_user(user_id):
        return User.query.get(int(user_id))

    # Importar blueprints
    from app.blueprints.auth import auth_bp
    from app.blueprints.dashboard import dashboard_bp
    from app.blueprints.admin import admin_bp
    from app.blueprints.equipment import equipment_bp
    from app.blueprints.work_orders import work_orders_bp
    from app.blueprints.attachments import attachments_bp
    from app.blueprints.criticality import criticality_bp
    from app.blueprints.settings import settings_bp
    from app.blueprints.notifications import notifications_bp
    from app.scheduler import start_scheduler
    from app.blueprints.reports import reports_bp
    from app.blueprints.preventive import preventive_bp
    from app.blueprints.spare_parts import spare_parts_bp
    from app.blueprints.autonomous import autonomous_bp
    from app.blueprints.minutes import minutes_bp
    from app.blueprints.line_stops import line_stops_bp
    from app.blueprints.ram_dashboard import ram_dashboard_bp
    from app.blueprints.external_services import external_services_bp
    from app.roadmap import bp as roadmap_bp
    # Módulos del roadmap 2026
    from app.blueprints.incidents import incidents_bp
    from app.blueprints.tools import tools_bp
    from app.blueprints.safety import safety_bp
    from app.blueprints.documents import documents_bp
    from app.blueprints.qr import qr_bp
    from app.blueprints.consumables import consumables_bp
    from app.core.routes import config_bp
    from app.blueprints.assets import assets_bp
    from app.blueprints.reliability import reliability_bp
    from app.blueprints.tableros import tableros_bp
    from app.blueprints.carga import carga_bp
    try:
        from app.blueprints.processes import processes_bp
    except ImportError:  # módulo opcional
        processes_bp = None
    try:
        from app.blueprints.metodo import metodo_bp
    except ImportError:  # módulo opcional
        metodo_bp = None
    try:
        from app.blueprints.informes import informes_bp
    except ImportError:  # módulo opcional
        informes_bp = None
    try:
        from app.blueprints.workflows import workflows_bp
    except ImportError:  # módulo opcional
        workflows_bp = None
    try:
        from app.blueprints.environments import environments_bp
    except ImportError:  # módulo opcional
        environments_bp = None

    # Registrar blueprints
    app.register_blueprint(auth_bp, url_prefix='/auth')
    app.register_blueprint(dashboard_bp, url_prefix='/')
    app.register_blueprint(admin_bp)
    app.register_blueprint(equipment_bp)
    app.register_blueprint(work_orders_bp)
    app.register_blueprint(attachments_bp)
    app.register_blueprint(criticality_bp)
    app.register_blueprint(settings_bp)
    app.register_blueprint(notifications_bp)
    app.register_blueprint(reports_bp)
    app.register_blueprint(preventive_bp)
    app.register_blueprint(spare_parts_bp)
    app.register_blueprint(autonomous_bp)
    app.register_blueprint(minutes_bp)
    app.register_blueprint(line_stops_bp)
    app.register_blueprint(ram_dashboard_bp)
    app.register_blueprint(external_services_bp)
    app.register_blueprint(roadmap_bp)
    app.register_blueprint(incidents_bp)
    app.register_blueprint(tools_bp)
    app.register_blueprint(safety_bp)
    app.register_blueprint(documents_bp)
    app.register_blueprint(qr_bp)
    app.register_blueprint(consumables_bp)
    app.register_blueprint(config_bp)
    app.register_blueprint(assets_bp)
    app.register_blueprint(reliability_bp)
    app.register_blueprint(tableros_bp)
    app.register_blueprint(carga_bp)
    if processes_bp is not None:
        app.register_blueprint(processes_bp)
    from app.blueprints.implantacion import implantacion_bp
    app.register_blueprint(implantacion_bp)
    if metodo_bp is not None:
        app.register_blueprint(metodo_bp)
    if informes_bp is not None:
        app.register_blueprint(informes_bp)
    if workflows_bp is not None:
        app.register_blueprint(workflows_bp)
    if environments_bp is not None:
        app.register_blueprint(environments_bp)
    from app.blueprints.sencillo import sencillo_bp, install as install_simple
    app.register_blueprint(sencillo_bp)            # modo sencillo
    install_simple(app)
    from app.blueprints.mediciones import mediciones_bp
    app.register_blueprint(mediciones_bp)          # muestreos, tiempo operativo y lecturas
    from app.blueprints.personal import personal_bp
    app.register_blueprint(personal_bp)            # costos de personal (nómina)
    from app.blueprints.compras import compras_bp
    app.register_blueprint(compras_bp)             # proveedores, órdenes de compra y presupuesto
    from app.blueprints.movil import movil_bp
    app.register_blueprint(movil_bp)               # app del técnico para celular (v2.23)
    from app.blueprints.epp import epp_bp
    app.register_blueprint(epp_bp)                 # equipo de protección personal
    from app.blueprints.capacitacion import capacitacion_bp
    app.register_blueprint(capacitacion_bp)        # cursos, sesiones y vigencia de la formación

    # Control de acceso por perfiles (módulo × acción) y menú jerárquico
    from app.core import access
    access.install(app)
    from app.core import status_catalog
    status_catalog.install(app)        # catálogo único de estados, prioridades y puestos
    from app.core import record_codes
    record_codes.install(app)          # código único automático (o escrito a mano) en cada registro
    from app.core import doc_numbers  # noqa: F401  folio automático de paros, bloqueos, reservas, movimientos
    from app.core import doc_flow
    doc_flow.install(app)              # flujo de documentos y mapa del proceso (origen -> OT -> cierre -> costo)
    from app.core import flows as _flows
    _flows.install(app)                # recorridos con carriles por puesto
    from app.core import windows
    windows.install(app)
    from app.core import quickadd
    quickadd.install(app)              # botón + en las listas desplegables
    from app.core import assistant_routes
    assistant_routes.install(app)      # burbuja del asistente
    from app.services.units import choices as _unit_choices
    app.jinja_env.globals['unit_choices'] = _unit_choices      # unidades estandarizadas en formularios
    from app.services.money import fmt as _fmt_money
    app.jinja_env.globals['fmt_money'] = _fmt_money            # importe con el símbolo de su moneda
    from app.models.change_log import history as _change_history
    app.jinja_env.globals['change_history'] = _change_history  # registro de cambios de un registro
    from app.services.masters import failure_modes as _failure_modes, TASK_SOURCES as _task_sources
    app.jinja_env.globals['failure_modes'] = _failure_modes    # modos de falla para clasificar correctivos
    app.jinja_env.globals['task_sources'] = _task_sources      # origen de las tareas de un plan
    from app.models.tech_spec import spec_text as _spec_text
    app.jinja_env.filters['spec_text'] = _spec_text             # valor legible de un dato técnico
    from app.services.num_words import amount_words as _amount_words, quantity_words as _quantity_words
    app.jinja_env.globals['en_letras'] = _amount_words          # monto en letras: en_letras(1250.5, 'MXN')
    app.jinja_env.globals['cantidad_en_letras'] = _quantity_words

    def _money_words_attrs():
        """Atributos del <body> para que money.js escriba en letra los importes que se muestran (v2.23)."""
        try:
            from app.core.settings_schema import cfg
            from app.services.money import base_code
            return {'base': base_code(), 'tables': '1' if cfg('money.words_in_tables') else '0'}
        except Exception:   # noqa: BLE001
            return {'base': 'MXN', 'tables': '1'}
    app.jinja_env.globals['money_words_attrs'] = _money_words_attrs
    def _stock_class_info():
        from app.blueprints.metodo.services import STOCK_CLASSES, STOCK_CLASS_HELP
        return {'classes': STOCK_CLASSES, 'help': STOCK_CLASS_HELP}
    app.jinja_env.globals['stock_class_info'] = _stock_class_info  # clases A/B/C de repuesto con su significado

    @app.context_processor
    def inject_today():
        """Contador del botón «Mi trabajo» del encabezado (preventivos de hoy + mis OTs abiertas)."""
        from flask import request
        try:
            if not current_user.is_authenticated or request.endpoint in ('static', None) or request.headers.get('Sec-Fetch-Dest') == 'iframe':
                return {}
            from app.blueprints.tableros.routes import today_counts
            return {'sami_today': today_counts(current_user)['total']}
        except Exception:   # noqa: BLE001
            db.session.rollback()
            return {}

    @app.context_processor
    def inject_menu():
        from app.core.navigation import build_menu
        try:
            return {'sami_menu': build_menu(current_user, access.can)}
        except Exception:
            app.logger.exception('No se pudo construir el menú')
            return {'sami_menu': []}

    @app.context_processor
    def inject_help():
        from flask import request
        from app.core import help as help_texts
        endpoint = request.endpoint if request else None
        return {'screen_help': help_texts.page_help(endpoint), 'field_helps': help_texts.for_screen(endpoint),
                'help_glossary': help_texts.GLOSSARY}

    @app.context_processor
    def inject_brand():
        from app.core.branding import context
        return context()

    @app.context_processor
    def inject_ui_settings():
        from app.core.settings_schema import cfg
        try:
            return {'ui_primary_color': cfg('ui.primary_color'), 'ui_sidebar_collapsed': cfg('ui.sidebar_collapsed'),
                    'ui_show_tips': cfg('ui.show_process_tips')}
        except Exception:
            return {'ui_primary_color': '#1f4e78', 'ui_sidebar_collapsed': False, 'ui_show_tips': False}

    # ============================================
    # REGISTRAR COMANDOS CLI
    # ============================================
    from app.cli import register_commands
    register_commands(app)

    # ============================================
    # INICIALIZAR CONFIGURACIONES POR DEFECTO
    # ============================================
    def init_default_settings():
        """Inicializa valores por defecto en la tabla settings si no existen."""
        from app.models.setting import Setting
        defaults = {
            'timezone': 'America/Mexico_City',
            'date_format': '%d/%m/%Y',
            'datetime_format': '%d/%m/%Y %H:%M',
            'company_name': 'Sistema de Mantenimiento'
        }
        for key, default_value in defaults.items():
            if Setting.get(key) is None:
                Setting.set(key, default_value)
                print(f"✅ Configuración por defecto '{key}' = '{default_value}' creada.")

    # ============================================================
    # REGISTRAR TIPOS DE PDF EN EL PROCESO WEB (CONTEXTO DE APLICACIÓN)
    # ============================================================
    # Este registro es necesario para que los generadores de PDF
    # estén disponibles en memoria cuando el servidor maneje peticiones.
    # Aunque las plantillas ya existen en la BD, los generadores
    # específicos (WorkOrderPDF, PreventiveWorkOrderPDF, etc.)
    # deben cargarse en el diccionario _templates de PDFRegistry.
    # ============================================================
    with app.app_context():
        # Crear tablas faltantes (no altera tablas existentes). En SQLite es
        # la forma de inicializar una instalación nueva; en MySQL agrega las
        # tablas de los módulos nuevos sin tocar datos.
        if os.environ.get('DB_AUTO_CREATE', '1') != '0':
            from app.core.locks import file_lock
            try:
              # Varias PCs pueden arrancar a la vez contra la misma carpeta de datos
              with file_lock('init', timeout=90):
                from app.services.bootstrap import ensure_schema, seed_new_rules
                ensure_schema()
                from app.core.schema_migrations import ensure_columns
                ensure_columns()
                if not app.config.get('TESTING'):
                    from app.core.doc_numbers import backfill
                    backfill()          # folio a documentos anteriores a 2.20 (con respaldo previo)
                seed_new_rules()
                from app.core.notification_catalog import sync_rules
                sync_rules()                # catálogo de avisos: crea los que falten (v2.21)
                from app.services.units import seed_units
                seed_units()                # unidades de medida estandarizadas
                from app.services.masters import seed_failure_modes
                seed_failure_modes()        # lista de modos de falla para clasificar correctivos
                from app.models.tech_spec import seed_defaults as seed_tech_specs
                seed_tech_specs()           # catálogo inicial de datos técnicos
                from app.blueprints.safety.services import seed_default_procedure
                seed_default_procedure()
                from app.core.access import seed_profiles
                seed_profiles()
                from app.services.bootstrap import ensure_base_catalogs
                ensure_base_catalogs()      # base nueva de Pruebas/Capacitación: monedas, ajustes y reglas
                from app.blueprints.line_stops.catalog import seed_catalogs
                seed_catalogs()             # causas de paro y puestos por defecto (v2.21)
                from app.blueprints.line_stops.membership import seed_members
                seed_members()
                from app.services.schedule_service import sync_all_groups
                sync_all_groups()
            except Exception as e:
                app.logger.error(f"Error creando/verificando el esquema: {e}")
                print(f"⚠️ Error creando/verificando el esquema: {e}")

        try:
            from app.services.pdf_registry import register_pdf_types
            register_pdf_types()
            app.logger.info("Tipos de PDF registrados correctamente en el proceso web")
            print("✅ Tipos de PDF registrados correctamente en el proceso web")
        except Exception as e:
            app.logger.error(f"Error registrando tipos de PDF: {e}")
            print(f"⚠️ Error registrando tipos de PDF: {e}")

        # Inicializar configuraciones por defecto si no existen
        try:
            init_default_settings()
        except Exception as e:
            print(f"⚠️ Error inicializando configuraciones por defecto: {e}")

    # ============================================================
    # INICIAR SCHEDULER SOLO SI NO ESTAMOS EN MODO DEBUG
    # ============================================================
    if app.config.get('SCHEDULER_ENABLED', True) and not app.testing and not app.debug:
        scheduler = start_scheduler(app)
        app.scheduler = scheduler
    else:
        print("ℹ️ Scheduler desactivado (debug/pruebas o SCHEDULER_ENABLED=0).")
        app.scheduler = None

    # ============================================
    # CONTEXT PROCESSORS (DENTRO de create_app)
    # ============================================

    @app.context_processor
    def inject_notifications():
        from app.models.notification import Notification
        if current_user and current_user.is_authenticated:
            unread_count = Notification.query.filter_by(user_id=current_user.id, is_read=False).filter(
                Notification.in_app.isnot(False)).count()
            recent = Notification.query.filter_by(user_id=current_user.id).filter(
                Notification.in_app.isnot(False)).order_by(Notification.created_at.desc()).limit(5).all()
            return dict(unread_count=unread_count, recent_notifications=recent)
        return dict(unread_count=0, recent_notifications=[])

    @app.context_processor
    def inject_company():
        from app.models.setting import Setting
        return {
            'company_name': Setting.get('company_name', 'Sistema de Mantenimiento'),
            'company_logo': Setting.get('company_logo', '')
        }

    @app.context_processor
    def utility_processor():
        from app.utils import format_datetime, format_date, localize_datetime, time_ago
        from app.blueprints.line_stops.services import get_elapsed_seconds
        from app.utils.currency_utils import format_amount, format_amount_for_user, format_amount_advanced
        return dict(
            format_datetime=format_datetime,
            format_date=format_date,
            localize_datetime=localize_datetime,
            time_ago=time_ago,
            get_elapsed_seconds=get_elapsed_seconds,
            format_amount=format_amount,
            format_amount_for_user=format_amount_for_user,
            format_amount_advanced=format_amount_advanced,
            inf=float('inf')
        )

    @app.context_processor
    def inject_conversion_mode():
        mode = 'original'
        if current_user and current_user.is_authenticated:
            pref = getattr(current_user, 'currency_preference', None)
            if pref is not None:
                if isinstance(pref, list):
                    pref = pref[0] if len(pref) > 0 else None
                if pref is not None and hasattr(pref, 'conversion_mode'):
                    mode = pref.conversion_mode
        return {'user_conversion_mode': mode}

    # Filtro para formato de moneda
    @app.template_filter('format_currency')
    def format_currency(value):
        if value is None:
            return ''
        try:
            return f"{value:,.2f}".replace(',', ' ')
        except:
            return str(value)

    # ============================================
    # FILTRO PARA CONVERTIR JSON EN DICCIONARIO (para datos técnicos)
    # ============================================
    @app.template_filter('from_json')
    def from_json_filter(value):
        """Convierte un string JSON en un diccionario Python para usar en templates"""
        if not value:
            return {}
        try:
            return json.loads(value)
        except (json.JSONDecodeError, TypeError):
            return {}

    # Ruta raíz
    @app.route('/')
    def root():
        if current_user and current_user.is_authenticated:
            return redirect(url_for('dashboard.index'))
        return redirect(url_for('auth.login'))

    @app.context_processor
    def inject_pdf_templates():
        from app.models.pdf_template import PDFTemplate
        templates = PDFTemplate.query.filter_by(is_active=True).all()
        return dict(pdf_templates=templates)

    # ============================================
    # CONTADOR DE TAREAS PENDIENTES PARA MINUTAS
    # ============================================
    @app.context_processor
    def inject_minutes_pending_count():
        from app.blueprints.minutes.services import count_user_pending_tasks
        if current_user and current_user.is_authenticated:
            pending_count = count_user_pending_tasks(current_user.id)
            return {'minutes_pending_tasks': pending_count}
        return {'minutes_pending_tasks': 0}

    return app