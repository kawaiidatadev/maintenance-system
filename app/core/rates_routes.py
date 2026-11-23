"""Captura manual de tasas de cambio por fecha (indispensable en planta sin internet)."""
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import db
from app.core.access import audit
from app.core.routes import config_bp, require


@config_bp.route('/exchange-rates', methods=['GET', 'POST'])
@login_required
def exchange_rates():
    require('ver')
    from app.models.currency import Currency, ExchangeRate
    from app.services.money import base_code, find_rate
    base = base_code()
    currencies = Currency.query.order_by(Currency.is_active.desc(), Currency.code).all()
    if request.method == 'POST':
        require('configurar')
        try:
            from_code = request.form['from_code']
            to_code = request.form.get('to_code') or base
            rate = Decimal(request.form['rate'].replace(',', '.'))
            day = datetime.strptime(request.form['date'], '%Y-%m-%d').date()
        except (KeyError, ValueError, InvalidOperation):
            flash('Datos inválidos: revisa moneda, fecha y tasa.', 'danger')
            return redirect(request.url)
        if rate <= 0 or from_code == to_code:
            flash('La tasa debe ser mayor a cero y entre monedas distintas.', 'danger')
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
        db.session.commit()
        audit('settings', 'Tasa de cambio', f'1 {from_code} = {rate} {to_code} ({day:%d/%m/%Y})'
              + (f' (antes {old})' if old is not None else ''))
        flash(f'Tasa guardada: 1 {from_code} = {rate} {to_code} el {day:%d/%m/%Y}.', 'success')
        return redirect(url_for('config.exchange_rates', currency=from_code))

    selected = request.args.get('currency')
    query = ExchangeRate.query.order_by(ExchangeRate.date.desc())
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
        status.append({'code': c.code, 'name': c.name, 'rate': rate, 'date': when, 'method': method,
                       'stale': bool(when and (today - when).days > 7)})
    return render_template('config/exchange_rates.html', currencies=currencies, rates=rates, base=base,
                           status=status, selected=selected, today=today)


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
