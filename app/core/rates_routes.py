"""Monedas y tasas de cambio en una sola pantalla: moneda base, monedas, tasas vigentes, actualización
automática (segundo plano) y captura manual por fecha (indispensable en planta sin internet)."""
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import db
from app.core.access import audit
from app.core.routes import config_bp, require


def _currencies_in_use():
    """Códigos usados en equipos, refacciones, servicios externos y consumos (no se pueden borrar)."""
    used = set()
    try:
        from app.blueprints.external_services.models import ExternalService
        from app.blueprints.spare_parts.models import SparePart
        from app.models.equipment import Equipment
        for model in (Equipment, SparePart, ExternalService):
            used |= {c for (c,) in db.session.query(model.currency_code).filter(model.currency_code.isnot(None)).distinct()}
    except Exception:   # noqa: BLE001 - un módulo ausente no impide mostrar la pantalla
        pass
    return used


@config_bp.route('/exchange-rates', methods=['GET', 'POST'])
@login_required
def exchange_rates():
    require('ver')
    from app.models.currency import Currency, ExchangeRate
    from app.models.setting import Setting
    from app.services import rates_updater
    from app.services.money import base_code, find_rate
    base = base_code()
    currencies = Currency.query.order_by(Currency.is_active.desc(), Currency.code).all()
    if request.method == 'POST':
        require('configurar')
        try:
            from_code = request.form['from_code']
            to_code = request.form.get('to_code') or base
            rate = Decimal(request.form['rate'].replace(',', '.').strip())
            day = datetime.strptime(request.form['date'], '%Y-%m-%d').date()
        except (KeyError, ValueError, InvalidOperation):
            flash('Datos inválidos: revisa moneda, fecha y tasa.', 'danger')
            return redirect(request.url)
        if rate <= 0 or from_code == to_code:
            flash('La tasa debe ser mayor a cero y entre monedas distintas.', 'danger')
            return redirect(request.url)
        if day > date.today():
            flash('No se capturan tasas de días futuros.', 'danger')
            return redirect(request.url)
        cur = {c.code: c for c in currencies}
        if from_code not in cur or to_code not in cur:
            flash('Moneda desconocida.', 'danger')
            return redirect(request.url)
        entry = ExchangeRate.query.filter_by(from_currency_id=cur[from_code].id, to_currency_id=cur[to_code].id,
                                             date=day).first()
        old = entry.rate if entry else None
        if not entry:
            entry = ExchangeRate(from_currency_id=cur[from_code].id, to_currency_id=cur[to_code].id, date=day)
            db.session.add(entry)
        entry.rate = rate
        entry.source = 'manual'
        db.session.commit()
        audit('settings', 'Tasa de cambio', f'1 {from_code} = {rate} {to_code} ({day:%d/%m/%Y})'
              + (f' (antes {old})' if old is not None else ''))
        flash(f'Tasa guardada: 1 {from_code} = {rate} {to_code} el {day:%d/%m/%Y}. '
              'Las capturas manuales no se reemplazan con la actualización automática.', 'success')
        return redirect(url_for('config.exchange_rates', currency=from_code))

    selected = request.args.get('currency')
    query = ExchangeRate.query.order_by(ExchangeRate.date.desc(), ExchangeRate.id.desc())
    if selected:
        sel = next((c for c in currencies if c.code == selected), None)
        if sel:
            query = query.filter((ExchangeRate.from_currency_id == sel.id) | (ExchangeRate.to_currency_id == sel.id))
    rates = query.limit(300).all()
    today = date.today()
    status = []
    for c in currencies:
        if c.code == base or not c.is_active:
            continue
        rate, when, method = find_rate(c.code, base, today)
        latest = (ExchangeRate.query.filter_by(from_currency_id=c.id).order_by(ExchangeRate.date.desc()).first())
        status.append({'code': c.code, 'name': c.name, 'rate': rate, 'date': when, 'method': method,
                       'source': (latest.source or 'manual') if latest and latest.date == when else None,
                       'stale': bool(when and (today - when).days > 7)})
    used = _currencies_in_use()
    with_rates = {r for (r,) in db.session.query(ExchangeRate.from_currency_id).distinct()} | \
                 {r for (r,) in db.session.query(ExchangeRate.to_currency_id).distinct()}
    return render_template('config/exchange_rates.html', currencies=currencies, rates=rates, base=base, status=status,
                           selected=selected, today=today, auto=rates_updater.status(), sources=rates_updater.SOURCES,
                           used=used, with_rates=with_rates, force_currency=Setting.get('force_currency') == 'true',
                           base_obj=next((c for c in currencies if c.code == base), None))


@config_bp.route('/exchange-rates/ajustes', methods=['POST'])
@login_required
def rates_settings():
    """Moneda base y actualización automática."""
    require('configurar')
    from app.models.currency import Currency
    from app.models.setting import Setting
    changes = []
    base_id = request.form.get('base_currency_id', type=int)
    if base_id:
        currency = db.session.get(Currency, base_id)
        if currency is None:
            flash('Moneda base no válida.', 'danger')
            return redirect(url_for('config.exchange_rates'))
        if str(base_id) != (Setting.get('base_currency_id') or ''):
            if not currency.is_active:
                currency.is_active = True
            Setting.set('base_currency_id', str(base_id))
            changes.append(f'moneda base {currency.code}')
    force = 'true' if request.form.get('force_currency') else 'false'
    if force != (Setting.get('force_currency') or 'false'):
        Setting.set('force_currency', force)
        changes.append('mostrar todo en moneda base' if force == 'true' else 'respetar la moneda de cada usuario')
    auto = 'true' if request.form.get('auto') else 'false'
    if auto != (Setting.get('rates.auto') or 'true'):
        Setting.set('rates.auto', auto)
        changes.append('actualización automática ' + ('activada' if auto == 'true' else 'desactivada'))
    interval = request.form.get('interval_hours', type=int)
    if interval in (1, 6, 12, 24) and str(interval) != (Setting.get('rates.interval_hours') or '12'):
        Setting.set('rates.interval_hours', str(interval))
        changes.append(f'cada {interval} h')
    token = (request.form.get('banxico_token') or '').strip()
    if request.form.get('banxico_clear'):
        Setting.set('rates.banxico_token', '')
        changes.append('token de Banxico eliminado')
    elif token:
        Setting.set('rates.banxico_token', token)
        changes.append('token de Banxico guardado')
    db.session.commit()
    try:
        from flask import g
        g.pop('_sami_rates', None)
    except Exception:   # noqa: BLE001
        pass
    if changes:
        audit('settings', 'Monedas y tasas', ', '.join(changes))
        flash('Guardado: ' + ', '.join(changes) + '.', 'success')
    else:
        flash('No hubo cambios.', 'info')
    return redirect(url_for('config.exchange_rates'))


@config_bp.route('/exchange-rates/actualizar', methods=['POST'])
@login_required
def rates_update_now():
    require('configurar')
    from app.services.rates_updater import update_now
    result = update_now(force=True)
    audit('settings', 'Actualizar tasas', result.get('message', ''))
    flash(result.get('message', ''), 'success' if result.get('ok') else 'warning')
    return redirect(url_for('config.exchange_rates'))


@config_bp.route('/exchange-rates/moneda/<int:currency_id>/estado', methods=['POST'])
@login_required
def currency_toggle(currency_id):
    require('configurar')
    from app.models.currency import Currency
    from app.services.money import base_code
    currency = Currency.query.get_or_404(currency_id)
    if currency.code == base_code() and currency.is_active:
        flash('La moneda base no se puede desactivar. Cambia primero la moneda base.', 'warning')
        return redirect(url_for('config.exchange_rates'))
    currency.is_active = not currency.is_active
    db.session.commit()
    audit('settings', 'Moneda ' + ('activada' if currency.is_active else 'desactivada'), currency.code)
    flash(f'{currency.code} {"activada" if currency.is_active else "desactivada"}.'
          + (' Si tiene fuente automática, su tasa se descargará en la próxima actualización.' if currency.is_active else ''),
          'success')
    return redirect(url_for('config.exchange_rates'))


@config_bp.route('/exchange-rates/moneda/<int:currency_id>/eliminar', methods=['POST'])
@login_required
def currency_delete(currency_id):
    require('configurar')
    from app.models.currency import Currency, ExchangeRate
    from app.services.money import base_code
    currency = Currency.query.get_or_404(currency_id)
    in_rates = ExchangeRate.query.filter((ExchangeRate.from_currency_id == currency.id)
                                         | (ExchangeRate.to_currency_id == currency.id)).first() is not None
    if currency.code == base_code() or currency.code in _currencies_in_use() or in_rates:
        flash(f'{currency.code} tiene montos o tasas registrados (o es la moneda base): no se elimina para no perder '
              'historia. Desactívala si ya no se usa.', 'warning')
        return redirect(url_for('config.exchange_rates'))
    code = currency.code
    db.session.delete(currency)
    db.session.commit()
    audit('settings', 'Moneda eliminada', code)
    flash(f'Moneda {code} eliminada.', 'info')
    return redirect(url_for('config.exchange_rates'))


@config_bp.route('/exchange-rates/<int:rate_id>/delete', methods=['POST'])
@login_required
def exchange_rate_delete(rate_id):
    require('configurar')
    from app.models.currency import ExchangeRate
    entry = ExchangeRate.query.get_or_404(rate_id)
    text = f'1 {entry.from_currency.code} = {entry.rate} {entry.to_currency.code} ({entry.date:%d/%m/%Y})'
    db.session.delete(entry)
    db.session.commit()
    audit('settings', 'Tasa de cambio eliminada', text)
    flash('Tasa eliminada.', 'info')
    return redirect(url_for('config.exchange_rates'))
