from flask import Blueprint, render_template, jsonify, flash, redirect, url_for
from flask_login import login_required, current_user
from app import db
from app.models.work_order import WorkOrder
from app.models.equipment import Equipment
from app.models.user import User
from app.models.frequency_group import FrequencyGroup
from app.models.preventive_schedule import PreventiveSchedule
from datetime import datetime, timedelta
from sqlalchemy import func, text
from decimal import Decimal
import logging

# Configurar logger
logger = logging.getLogger(__name__)


# ============================================================
# FUNCIÓN AUXILIAR DE SEGURIDAD
# ============================================================

def safe_float(value, default=0.0):
    """Convierte a float de forma segura, manejando None, Decimal, str."""
    if value is None:
        return default
    if isinstance(value, Decimal):
        return float(value)
    try:
        return float(value)
    except (ValueError, TypeError):
        return default


def safe_div(numerator, denominator, default=0.0):
    """División segura manejando Decimal y división por cero."""
    try:
        if denominator == 0:
            return default
        num = safe_float(numerator)
        den = safe_float(denominator)
        if den == 0:
            return default
        return num / den
    except Exception:
        return default


def safe_round(value, decimals=1):
    """Redondeo seguro manejando None y Decimal."""
    try:
        if value is None:
            return 0
        return round(safe_float(value), decimals)
    except Exception:
        return 0


dashboard_bp = Blueprint('dashboard', __name__)


@dashboard_bp.route('/health')
def health():
    try:
        return jsonify({'status': 'ok', 'timestamp': datetime.utcnow().isoformat()})
    except Exception as e:
        logger.error(f"Error en health check: {str(e)}")
        return jsonify({'status': 'error', 'message': str(e)}), 500


@dashboard_bp.route('/upgrade')
@login_required
def upgrade():
    """Página de información de suscripción y upgrade."""
    try:
        plan = {
            'price': '$10,000 MXN',
            'period': 'mensual',
            'payment_link': 'https://mpago.la/174b7d8',
            'benefits': [
                'Sin límites en órdenes de trabajo',
                'Sin límites en equipos registrados',
                'Sin límites en refacciones',
                'Usuarios ilimitados',
                'Reportes avanzados',
                'Soporte prioritario'
            ],
            'features': [
                {'name': 'Órdenes de trabajo', 'free': 'Limitado (100)', 'unlimited': 'Ilimitado'},
                {'name': 'Equipos', 'free': 'Limitado (50)', 'unlimited': 'Ilimitado'},
                {'name': 'Refacciones', 'free': 'Limitado (200)', 'unlimited': 'Ilimitado'},
                {'name': 'Usuarios', 'free': 'Limitado (5)', 'unlimited': 'Ilimitado'},
                {'name': 'Reportes PDF', 'free': '✓', 'unlimited': '✓'},
                {'name': 'Soporte', 'free': 'Estándar', 'unlimited': 'Prioritario'},
            ]
        }
        return render_template('dashboard/upgrade.html', plan=plan)
    except Exception as e:
        logger.error(f"Error en upgrade: {str(e)}")
        flash('Error al cargar la página de upgrade.', 'danger')
        return redirect(url_for('dashboard.index'))


@dashboard_bp.route('/')
@login_required
def index():
    from app.services.dashboard_data import build
    return render_template('dashboard.html', d=build(current_user))


@dashboard_bp.route('buscar')
@login_required
def search():
    """Búsqueda global: equipos (código, nombre, serie, fabricante, ubicación, código ERP), OTs, refacciones y avisos."""
    from flask import request
    from app.services.equipment_360 import search as do_search
    q = (request.args.get('q') or '').strip()
    res = do_search(q, current_user)
    if request.args.get('ir') != '0' and len(res['equipment']) == 1 and not (res['orders'] or res['parts'] or res['incidents']):
        return redirect(url_for('equipment.view_equipment', id=res['equipment'][0].id))
    exact = next((e for e in res['equipment'] if e.code.lower() == q.lower()), None)
    if exact and request.args.get('ir') != '0':
        return redirect(url_for('equipment.view_equipment', id=exact.id))
    return render_template('search.html', q=q, res=res)
