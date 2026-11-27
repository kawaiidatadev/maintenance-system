"""Generador de la planta de ejemplo (ver app/services/sample_data.py para escenarios, ajustes y catálogos).

Cada método recorre un flujo real del sistema y deja la historia completa, con fechas coherentes y la bitácora
de estados paso a paso (creada → asignada → en ejecución → terminada → cerrada).
"""
import json
import math
import random
from datetime import date, timedelta
from decimal import Decimal

from app.services.sample_data import (AUTONOMOUS, EQUIPMENT_TYPES, EXTERNAL_JOBS, FAIL_RATE, FAILURES, LEADERS, LEGAL, MEASURES,
                                      OPEN_FRACTION, OPERATORS, P_ON_TIME, P_SKIP, PARTS_BY_CATEGORY, PLANS_BY_CATEGORY, PROVIDERS,
                                      RATE_START, SIZES, STOCK_OK, STOPS_PER_MONTH, TECHS, TOOLS, UTILITIES, _next_batch)


class Generator:
    def __init__(self, opts, user, now):
        self.o = opts
        self.user = user
        self.now = now.replace(microsecond=0)
        self.rnd = random.Random(opts.seed or None)
        self.batch = _next_batch()
        self.p = f'E{self.batch}-'
        self.summary = {}
        self.ot_seq = 0
        self.start = self.now - timedelta(days=30 * self.o.months)
        self.states = []            # bitácora de estados (se inserta al final, en bloque)
        self.moves = {}             # refacción -> [(fecha, -cantidad)] para cuadrar existencias
        self.rate = {}

    # --- utilidades ------------------------------------------------------------------------------------
    def code(self, text):
        return f'{self.p}{text}'

    def ago(self, days_max, days_min=0):
        seconds = self.rnd.uniform(days_min * 86400, days_max * 86400)
        return self.now - timedelta(seconds=seconds)

    def count(self, key, n=1):
        self.summary[key] = self.summary.get(key, 0) + n

    def next_ot(self):
        self.ot_seq += 1
        return self.code(f'OT{self.ot_seq:05d}')

    def state(self, entity, record_id, old, new, user, when, reason=None):
        self.states.append({'entity': entity, 'record_id': record_id, 'from_state': old, 'to_state': new,
                            'user_id': user.id if user else None, 'username': user.username if user else None,
                            'reason': reason, 'source': 'datos de ejemplo', 'out_of_flow': False, 'created_at': when})

    def _poisson(self, lam):
        if lam <= 0:
            return 0
        limit, k, p = math.exp(-lam), 0, 1.0
        while True:
            p *= self.rnd.random()
            if p <= limit:
                return k
            k += 1

    # --- orden general ---------------------------------------------------------------------------------
    def run(self):
        from sqlalchemy import event
        from app import db
        from app.core import states as states_mod
        from app.services.bootstrap import ensure_base_catalogs
        from app.services.money import base_code
        from app.services.units import seed_units
        ensure_base_catalogs()                     # base nueva sin monedas: los equipos las exigen (llave foránea)
        seed_units()
        try:
            self.cur = base_code() or 'MXN'
        except Exception:   # noqa: BLE001
            self.cur = 'MXN'
        self.rate = {self.cur: 1.0}
        # La bitácora automática anotaría «creada ya cerrada»; aquí se escribe la historia paso a paso
        session_cls = db.session.__class__
        listening = event.contains(session_cls, 'after_flush', states_mod._record_states)
        if listening:
            event.remove(session_cls, 'after_flush', states_mod._record_states)
        try:
            for step in (self.rates, self.people, self.structure, self.equipment, self.parts, self.tools, self.safety,
                         self.plans):
                step()
            db.session.commit()
            for step in (self.preventive_history, self.failures, self.direct_orders, self.external_services,
                         self.line_stops, self.autonomous, self.readings, self.payroll, self.operating_months,
                         self.sampling, self.process_variables, self.analysis, self.rcm, self.windows,
                         self.minutes, self.reservations, self.masters_v215, self.settle_stock):
                step()
            if self.states:
                db.session.execute(states_mod.StateChange.__table__.insert(), self.states)
                self.count('cambios de estado', len(self.states))
            db.session.commit()
        finally:
            if listening:
                event.listen(session_cls, 'after_flush', states_mod._record_states)
        self.summary['total'] = sum(v for v in self.summary.values() if isinstance(v, int))
        self.summary['prefijo'] = self.p
        return self.summary

    # --- catálogos -------------------------------------------------------------------------------------
    def rates(self):
        """Tasas semanales USD y EUR hacia la moneda base durante la historia (convierten servicios y compras)."""
        from app import db
        from app.models.currency import Currency, ExchangeRate
        base = Currency.query.filter_by(code=self.cur).first()
        if base is None:
            return
        for code, start in RATE_START.items():
            other = Currency.query.filter_by(code=code).first()
            if other is None or code == self.cur:
                continue
            existing = {r.date for r in ExchangeRate.query.filter_by(from_currency_id=other.id, to_currency_id=base.id)}
            value = start if self.cur == 'MXN' else 1.0
            day = self.start.date()
            while day <= self.now.date():
                value = round(value * (1 + self.rnd.uniform(-0.012, 0.013)), 4)
                if day not in existing:
                    db.session.add(ExchangeRate(from_currency_id=other.id, to_currency_id=base.id, rate=Decimal(str(value)),
                                                date=day, source='banxico' if code == 'USD' else 'ecb'))
                    self.count('tasas de cambio')
                day += timedelta(days=7)
            self.rate[code] = value
        db.session.flush()

    def people(self):
        from app import db
        from app.core.access import assign_profile
        from app.core.models import Profile
        from app.models.user import User
        n_tech = {'pequena': 4, 'mediana': 6, 'grande': 8}[self.o.size]
        n_lead = {'pequena': 2, 'mediana': 3, 'grande': 5}[self.o.size]
        specs = [(f'tecnico{i + 1}', TECHS[i], 'tecnico', 'Mantenimiento') for i in range(n_tech)]
        specs += [(f'lider{i + 1}', LEADERS[i], 'line_leader', 'Producción') for i in range(n_lead)]
        specs += [(f'operador{i + 1}', OPERATORS[i], 'line_leader', 'Producción') for i in range(2)]
        specs += [('supervisor', 'Laura Méndez', 'supervisor', 'Mantenimiento'),
                  ('almacen', 'Rosa Elena Campos', 'tecnico', 'Almacén'),
                  ('planeador', 'Arturo Benítez', 'supervisor', 'Mantenimiento')]
        self.techs, self.leaders, self.operators, self.staff = [], [], [], {}
        for key, name, role, dept in specs:
            username = f'e{self.batch}.{key}'
            u = User.query.filter_by(username=username).first()
            if u is None:
                u = User(username=username, email=f'{username}@ejemplo.invalid', full_name=f'{name} (ejemplo)',
                         department=dept, is_active=True, role=role)
                u.password_hash = '!ejemplo-sin-acceso'      # no corresponde a ninguna contraseña: no puede entrar
                db.session.add(u)
                db.session.flush()
                profile = Profile.query.filter_by(key='almacenista' if key == 'almacen' else role).first() \
                    or Profile.query.filter_by(key=role).first()
                if profile:
                    assign_profile(u, profile)
                self.count('usuarios')
            if key.startswith('tecnico'):
                self.techs.append(u)
            elif key.startswith('lider'):
                self.leaders.append(u)
            elif key.startswith('operador'):
                self.operators.append(u)
            self.staff[key] = u
        self.sup = self.staff['supervisor']
        self.boss = self.user if getattr(self.user, 'id', None) else self.sup

    def structure(self):
        from app import db
        from app.blueprints.assets.models import AssetLocation
        from app.models.areas import Area
        from app.models.system import System
        lines = SIZES[self.o.size][1]
        plant = AssetLocation(level='planta', code=self.code('P1'), name=f'Planta de ejemplo {self.batch}')
        db.session.add(plant)
        db.session.flush()
        self.loc = {}
        for key, name, level in (('CM', 'Cuarto de máquinas', 'area'), ('SUB', 'Subestación', 'area')):
            self.loc[key] = AssetLocation(level=level, code=self.code(f'P1-{key}'), name=name, parent_id=plant.id)
            db.session.add(self.loc[key])
        self.lines = []
        for i in range(1, lines + 1):
            node = AssetLocation(level='linea', code=self.code(f'P1-L{i}'), name=f'Línea {i}', parent_id=plant.id)
            db.session.add(node)
            self.lines.append(node)
        self.count('ubicaciones', 3 + lines)
        self.systems = {}
        for key, name, where in (('AIRE', 'Aire comprimido', 'Cuarto de máquinas'), ('ELEC', 'Distribución eléctrica', 'Subestación'),
                                 ('ENF', 'Agua helada', 'Cuarto de máquinas'), ('HID', 'Hidráulica de líneas', 'Líneas')):
            s = System(code=self.code(key)[:20], name=name, location=where)
            db.session.add(s)
            self.systems[key] = s
        self.count('sistemas', 4)
        area = Area.query.filter_by(name='Producción').first()
        if area is None:
            area = Area(name='Producción', is_active=True)
            db.session.add(area)
        db.session.flush()
        self.areas = {}
        for line in self.lines:
            a = Area.query.filter_by(name=line.name, parent_id=area.id).first()
            if a is None:
                a = Area(name=line.name, parent_id=area.id, is_active=True)
                db.session.add(a)
            self.areas[line.id] = a
        db.session.flush()

    def _criticality(self, weight):
        r = self.rnd.random()
        return 'A' if r < 0.15 * weight else ('B' if r < 0.15 * weight + 0.4 else 'C')

    def equipment(self):
        from app import db
        from app.models.equipment import Equipment
        per_line = SIZES[self.o.size][2]
        self.eqs, self.line_of = [], {}
        for line_index, line in enumerate(self.lines, start=1):
            types = self.rnd.sample(EQUIPMENT_TYPES, k=min(per_line, len(EQUIPMENT_TYPES)))
            for n, (cat, name, maker, model, sys_key, spec, cost, stop_cost, weight) in enumerate(types, start=1):
                e = Equipment(code=self.code(f'L{line_index}-{cat[:3].upper()}{n:02d}'), name=f'{name} L{line_index}-{n:02d}',
                              category=cat, location='Planta de ejemplo', plant_section=line.name, location_id=line.id,
                              system_id=self.systems[sys_key].id if sys_key else None, manufacturer=maker, model=model,
                              serial_number=f'SN{self.rnd.randint(100000, 999999)}', recommended_specialty=spec,
                              status='Operativo', criticality=self._criticality(weight), currency_code=self.cur,
                              equipment_cost=float(cost), downtime_cost=float(stop_cost), asset_level='equipo',
                              installation_date=date.today() - timedelta(days=self.rnd.randint(400, 3000)),
                              estimated_life_hours=float(self.rnd.choice((40000, 60000, 80000))),
                              operating_time_method='manual_fixed', daily_operating_hours=16.0, operating_days_per_week=6,
                              strategies='sistematico' + (',condicion' if weight >= 2 else ''))
                if self.o.scenario == 'critica' and line_index == 1:
                    e.criticality = 'A'
                e.calculate_repair_cost()
                db.session.add(e)
                self.eqs.append(e)
                self.line_of[id(e)] = line
        for cat, name, maker, model, sys_key, spec, cost, stop_cost, weight, where in UTILITIES[:3 + (self.o.size != 'pequena') * 2]:
            e = Equipment(code=self.code(f'{cat[:3].upper()}-01'), name=f'{name} 1', category=cat, location='Planta de ejemplo',
                          plant_section=self.loc[where].name, location_id=self.loc[where].id, system_id=self.systems[sys_key].id,
                          manufacturer=maker, model=model, recommended_specialty=spec, status='Operativo',
                          criticality=self._criticality(weight), currency_code=self.cur, equipment_cost=float(cost),
                          downtime_cost=float(stop_cost), asset_level='equipo', operating_time_method='manual_fixed',
                          daily_operating_hours=24.0, operating_days_per_week=7,
                          installation_date=date.today() - timedelta(days=self.rnd.randint(800, 4000)),
                          strategies='sistematico,predictivo' + (',reglamentario' if cat in LEGAL else ''),
                          has_legal_maintenance=cat in LEGAL, legal_requirements=LEGAL.get(cat))
            e.calculate_repair_cost()
            db.session.add(e)
            self.eqs.append(e)
        db.session.flush()
        self.components = {}
        for e in [x for x in self.eqs if x.criticality == 'A'][:8]:
            comp = Equipment(code=f'{e.code}-M1', name=f'Motor principal de {e.name.lower()}', category='Motor eléctrico',
                             location=e.location, plant_section=e.plant_section, location_id=e.location_id, parent_id=e.id,
                             asset_level='componente', manufacturer='WEG', status='Operativo', criticality='A',
                             currency_code=self.cur, strategies='predictivo')
            db.session.add(comp)
            self.components[e.id] = comp
            self.count('componentes')
        for e in self.eqs:
            e.update_operating_hours()
        self.count('equipos', len(self.eqs))
        db.session.flush()

    def parts(self):
        from app import db
        from app.blueprints.spare_parts.models import EquipmentSparePart, InventoryStock, SparePart, StockAlert
        self.parts_by_cat, self.low_parts, self.part_target = {}, [], {}
        seq = 0
        usd = RATE_START['USD']
        for cat in sorted({e.category for e in self.eqs}):
            for name, category, brand, price in PARTS_BY_CATEGORY.get(cat, []):
                seq += 1
                consumable = any(w in name.lower() for w in ('aceite', 'refrigerante', 'punta de contacto', 'filtro'))
                imported = brand in ('Fanuc', 'Rexroth', 'Hydac', 'Watlow', 'Sick', 'Ingun') and self.cur == 'MXN' and 'USD' in self.rate
                currency = 'USD' if imported else self.cur
                unit_price = round(price / usd, 2) if imported else price
                unit = 'cubeta' if 'cubeta' in name.lower() else ('L' if '20 L' in name else 'pza')
                part = SparePart(code=self.code(f'REF{seq:04d}'), name=name, item_type='consumable' if consumable else 'spare',
                                 unit=unit, category=category, brand=brand,
                                 supplier=self.rnd.choice(['Refacciones Industriales del Norte', 'Suministros del Bajío',
                                                           'Distribuidora Técnica de Occidente', f'{brand} México']),
                                 currency_code=currency, unit_price=Decimal(str(unit_price)), is_active=True,
                                 criticality=self.rnd.choice(['medium', 'high', 'critical', 'low']),
                                 stock_class=self.rnd.choice(['A', 'A', 'B', 'C']))
                db.session.add(part)
                db.session.flush()
                minimum = self.rnd.choice((2, 3, 4, 5, 6))
                ok = self.rnd.random() < STOCK_OK[self.o.inventario]
                target = self.rnd.randint(minimum + 1, minimum * 3) if ok else self.rnd.randint(0, max(0, minimum - 1))
                db.session.add(InventoryStock(spare_part_id=part.id, warehouse='General',
                                              location_shelf=f'{self.rnd.choice("ABCD")}-{self.rnd.randint(1, 9):02d}',
                                              current_stock=target, minimum_stock=minimum, reorder_point=minimum + 1,
                                              maximum_stock=minimum * 4))
                self.part_target[part.id] = target
                if not ok:
                    self.low_parts.append(part)
                    db.session.add(StockAlert(spare_part_id=part.id, warehouse='General',
                                              alert_type='low_stock' if target else 'out_of_stock', triggered_at=self.ago(20)))
                    self.count('alertas de existencia')
                self.parts_by_cat.setdefault(cat, []).append(part)
                self.count('refacciones')
        for e in self.eqs:
            for part in self.parts_by_cat.get(e.category, [])[:3]:
                db.session.add(EquipmentSparePart(equipment_id=e.id, spare_part_id=part.id,
                                                  quantity_required=self.rnd.choice((1, 1, 2))))
                self.count('refacciones por equipo')
        db.session.flush()

    def tools(self):
        from app import db
        from app.blueprints.tools.models import Tool
        self.tool_list = []
        for i, (name, cat, brand, calib) in enumerate(TOOLS, start=1):
            t = Tool(code=self.code(f'HER{i:03d}'), name=name, category=cat, brand=brand, location='Pañol de mantenimiento',
                     quantity=self.rnd.choice((1, 1, 2)), status='available', requires_calibration=calib, is_active=True,
                     calibration_due=(date.today() + timedelta(days=self.rnd.randint(-20, 200))) if calib else None)
            db.session.add(t)
            self.tool_list.append(t)
            self.count('herramientas')
        db.session.flush()

    def safety(self):
        from app import db
        from app.blueprints.safety.models import SafetyProcedure
        self.procedures = []
        for key, name, energy, steps in (
                ('LOTO-ELE', 'Bloqueo eléctrico de equipo', 'Eléctrica',
                 'Avisar al operador\nAbrir interruptor principal\nColocar candado y etiqueta\nVerificar ausencia de tensión'),
                ('LOTO-HID', 'Bloqueo de energía hidráulica', 'Hidráulica, eléctrica',
                 'Bajar el ariete a posición segura\nDesenergizar bomba\nLiberar presión del acumulador\nColocar candado y etiqueta')):
            proc = SafetyProcedure(code=self.code(key), name=name, procedure_type='LOTO (bloqueo / etiquetado)',
                                   energy_sources=energy, required_ppe='Lentes, guantes dieléctricos, casco', steps=steps,
                                   release_steps='Retirar herramientas\nRetirar candado y etiqueta\nAvisar al operador y probar',
                                   requires_photo_before=False, requires_photo_after=False, is_active=True,
                                   created_by_id=self.sup.id)
            db.session.add(proc)
            self.procedures.append(proc)
            self.count('procedimientos de seguridad')
        db.session.flush()

    def plans(self):
        from app import db
        from app.blueprints.spare_parts.models import ActivitySparePart
        from app.models.frequency_group import FrequencyGroup
        from app.models.preventive_activity import PreventiveActivity
        from app.models.standard_activity import StandardActivity
        from app.services import units as units_svc
        self.groups, self.group_acts = [], {}
        cats = sorted({e.category for e in self.eqs})
        if self.o.scenario == 'arranque':
            cats = cats[:max(1, len(cats) // 3)]         # pocos planes: el resto queda por armar
        act_seq = 0
        for cat in cats:
            if cat not in PLANS_BY_CATEGORY:
                continue
            name, ftype, fvalue, activities = PLANS_BY_CATEGORY[cat]
            legal = cat in LEGAL and self.o.scenario in ('auditoria', 'ordenada', 'refacciones', 'reactiva', 'critica')
            spec = next((t[5] for t in list(EQUIPMENT_TYPES) + list(UTILITIES) if t[0] == cat), 'Mecánico')
            specialty = 'inspeccion' if 'termograf' in name.lower() or 'inspecci' in name.lower() else                 {'Mecánico': 'mecanica', 'Electrónico': 'electronica', 'Eléctrico': 'electrica', 'Refrigeración': 'mecanica'}.get(spec, 'mecanica')
            g = FrequencyGroup(name=f'{name} ({self.p.rstrip("-")})', description=f'Plan de ejemplo para {cat.lower()}', specialty=specialty,
                               requires_shutdown=cat in ('Prensa', 'Inyectora', 'Subestación', 'Tablero eléctrico', 'Robot'),
                               freq_type=ftype, freq_value=fvalue, tolerance_days=3 if ftype != 'years' else 15,
                               responsible_role='specialized', is_active=True, plan_status='activo',
                               assigned_to_id=self.rnd.choice(self.techs).id, is_legal_requirement=legal,
                               legal_reference=LEGAL.get(cat) if legal else None)
            g.equipments = [e for e in self.eqs if e.category == cat]
            db.session.add(g)
            db.session.flush()
            acts = []
            for text in activities:
                act_seq += 1
                act = PreventiveActivity(code=self.code(f'ACT{act_seq:03d}'), name=text, group_id=g.id, is_active=True)
                for word, unit_code, low, high in MEASURES:
                    if word in text.lower():
                        unit = units_svc.find(unit_code)
                        if unit is not None:
                            act.measure_unit_id, act.measure_min, act.measure_max = unit.id, low, high
                            act._unit_code = unit.code
                        break
                db.session.add(act)
                acts.append(act)
                if not StandardActivity.query.filter_by(name=text).first():
                    db.session.add(StandardActivity(name=text, category=cat, is_active=True,
                                                    estimated_duration_min=self.rnd.choice((15, 20, 30, 45, 60)),
                                                    default_freq_type=ftype, default_freq_value=fvalue,
                                                    measure_unit_id=act.measure_unit_id))
            db.session.flush()
            consumables = [pt for pt in self.parts_by_cat.get(cat, []) if pt.item_type == 'consumable']
            if consumables and acts:
                db.session.add(ActivitySparePart(preventive_activity_id=acts[0].id, spare_part_id=consumables[0].id,
                                                 quantity_required=1))
            self.group_acts[g.id] = (acts, consumables[:1])
            self.groups.append(g)
            self.count('actividades de plan', len(acts))
            self.count('mediciones definidas', sum(1 for a in acts if a.measure_unit_id))
        self.count('planes', len(self.groups))
        db.session.flush()

    def _interval(self, g):
        return {'days': timedelta(days=g.freq_value), 'weeks': timedelta(weeks=g.freq_value),
                'months': timedelta(days=30 * g.freq_value), 'years': timedelta(days=365 * g.freq_value)}[g.freq_type]

    # --- material ---------------------------------------------------------------------------------------
    def consume(self, part, qty, when, wo, equipment_id, user, work_type, log_id=None, activity_id=None, group_id=None):
        from app import db
        from app.blueprints.consumables.models import ConsumptionRecord
        from app.blueprints.spare_parts.models import SparePartMovement
        rate = Decimal(str(self.rate.get(part.currency_code or self.cur, 1.0)))
        price = Decimal(str(part.unit_price or 0))
        db.session.add(ConsumptionRecord(spare_part_id=part.id, quantity=Decimal(str(qty)), equipment_id=equipment_id,
                                         work_order_id=wo.id if wo else None, execution_log_id=log_id, activity_id=activity_id,
                                         group_id=group_id, work_type=work_type, unit_cost=price, currency_code=part.currency_code,
                                         rate_to_base=rate, unit_cost_base=price * rate, user_id=user.id, created_at=when))
        db.session.add(SparePartMovement(spare_part_id=part.id, warehouse='General', movement_type='out', quantity=qty,
                                         reference_number=wo.number if wo else None, work_order_id=wo.id if wo else None,
                                         preventive_execution_log_id=log_id,
                                         description=f'Consumo en {wo.number}' if wo else 'Consumo en preventivo',
                                         performed_by_id=self.staff['almacen'].id, created_at=when))
        self.moves.setdefault(part.id, []).append((when, -qty))
        self.count('consumos de material')
        self.count('movimientos de almacén')

    def settle_stock(self):
        """Compras a lo largo de la historia e inventario inicial, cuadrados con la existencia final."""
        from app import db
        from app.blueprints.spare_parts.models import SparePartMovement
        oc = 0
        for part_id, target in self.part_target.items():
            outs = -sum(q for _, q in self.moves.get(part_id, []))
            purchases, remaining = [], outs
            while remaining > 0 and len(purchases) < 12:
                lot = self.rnd.randint(2, 8)
                purchases.append(lot)
                remaining -= lot
            opening = target - sum(purchases) + outs
            while opening < 0 and purchases:          # se compró de más: se quitan compras
                lot = purchases.pop()
                opening += lot
            if opening < 0:
                opening = 0
            db.session.add(SparePartMovement(spare_part_id=part_id, warehouse='General', movement_type='in', quantity=opening,
                                             reference_number='INV-INICIAL', description='Inventario inicial (conteo físico)',
                                             performed_by_id=self.staff['almacen'].id, created_at=self.start - timedelta(days=1)))
            self.count('movimientos de almacén')
            for lot in purchases:
                oc += 1
                db.session.add(SparePartMovement(spare_part_id=part_id, warehouse='General', movement_type='in', quantity=lot,
                                                 reference_number=self.code(f'OC{oc:05d}'), description='Entrada por compra',
                                                 performed_by_id=self.staff['almacen'].id, created_at=self.ago(30 * self.o.months)))
                self.count('compras')
                self.count('movimientos de almacén')
        db.session.flush()

    # --- preventivo ------------------------------------------------------------------------------------
    def preventive_history(self):
        """Ejecuciones de cada plan: a tiempo, tarde u omitidas, con mediciones (algunas fuera de rango) y consumibles."""
        from app import db
        from app.models.preventive_execution_log import PreventiveExecutionLog
        from app.models.preventive_schedule import PreventiveSchedule
        from app.models.work_order import WorkOrder
        from app.services import schedule_service
        history = self.o.scenario != 'arranque'
        for g in self.groups:
            schedule_service.sync_group_schedules(g, commit=False)
            db.session.flush()
            step = self._interval(g)
            tol = timedelta(days=g.tolerance_days or 2)
            acts, consumables = self.group_acts.get(g.id, ([], []))
            n_acts = len(acts) or 1
            for s in PreventiveSchedule.query.filter_by(group_id=g.id).filter(PreventiveSchedule.equipment_id.isnot(None)):
                due = self.start + timedelta(days=self.rnd.uniform(0, step.days or 1))
                last = None
                while history and due < self.now:
                    if self.rnd.random() < P_SKIP[self.o.cumplimiento]:
                        if due + step >= self.now:
                            break
                        due = due + step
                        continue
                    on_time = self.rnd.random() < P_ON_TIME[self.o.cumplimiento]
                    delay = timedelta(days=self.rnd.uniform(0, tol.days)) if on_time else tol + timedelta(days=self.rnd.uniform(2, 15))
                    when = min(due + delay, self.now - timedelta(hours=1))
                    tech = self.rnd.choice(self.techs)
                    minutes = self.rnd.choice((20, 30, 45, 60, 90))
                    measurements = {}
                    for act in acts:
                        item = {'name': act.name, 'completed': True, 'duration_seconds': minutes * 60 // n_acts,
                                'measured_value': '', 'unit': ''}
                        if act.measure_unit_id:
                            low = act.measure_min if act.measure_min is not None else 0
                            high = act.measure_max if act.measure_max is not None else low * 3 + 10
                            span = (high - low) or 1
                            value = round(self.rnd.uniform(low - span * 0.15, high + span * 0.15), 2)
                            item.update(measured_value=str(value), unit=getattr(act, '_unit_code', ''),
                                        out_of_range=bool((act.measure_min is not None and value < act.measure_min)
                                                          or (act.measure_max is not None and value > act.measure_max)))
                            self.count('mediciones registradas')
                        measurements[str(act.id)] = item
                    created = when - timedelta(minutes=minutes, days=1)
                    wo = WorkOrder(number=self.next_ot(), equipment_id=s.equipment_id, work_type='preventive',
                                   problem_description=f'Preventivo: {g.name}', created_by_id=self.boss.id,
                                   assigned_to_id=tech.id, created_at=created, assigned_at=created,
                                   start_date=when - timedelta(minutes=minutes), completion_date=when, closed_at=when,
                                   closed_by_id=self.boss.id, status='closed', preventive_schedule_id=s.id,
                                   work_performed='Se realizaron las actividades del plan.', completion_state='total',
                                   measurements=measurements or None)
                    db.session.add(wo)
                    db.session.flush()
                    log = PreventiveExecutionLog(group_id=g.id, equipment_id=s.equipment_id, executed_at=when,
                                                 executed_by_id=tech.id, work_order_id=wo.id, duration_minutes=minutes,
                                                 completed_activities=n_acts, total_activities=n_acts, notes='Ejecución de ejemplo')
                    db.session.add(log)
                    db.session.flush()
                    for part in consumables:
                        self.consume(part, 1, when, wo, s.equipment_id, tech, 'preventive', log_id=log.id,
                                     activity_id=acts[0].id if acts else None, group_id=g.id)
                    self.state('work_order', wo.id, None, 'closed', tech, when, 'Preventivo ejecutado')
                    last = when
                    self.count('preventivos ejecutados')
                    due = when + step
                s.last_execution_date = last
                s.next_due_date = due if last or not history else self.start + step
                if s.next_due_date < self.now:
                    self.count('preventivos vencidos')
        db.session.flush()

    # --- correctivo: aviso -> revisión -> OT -> asignación -> ejecución -> cierre ----------------------
    def _fail_rate(self, e):
        base = FAIL_RATE[self.o.fallas] * {'A': 1.4, 'B': 1.0, 'C': 0.6}.get(e.criticality, 1.0)
        if self.o.scenario == 'critica':
            base *= 3.0 if self.line_of.get(id(e)) is self.lines[0] else 0.5
        return base * 1.6

    def _leader_for(self, e):
        line = self.line_of.get(id(e))
        if line is None:
            return self.leaders[-1]
        return self.leaders[self.lines.index(line) % len(self.leaders)]

    def _incident_category(self, spec):
        return {'Mecánico': 'Mecánica', 'Electrónico': 'Eléctrica', 'Eléctrico': 'Eléctrica',
                'Refrigeración': 'Neumática / Hidráulica'}.get(spec, 'Otro')

    def _inc_step(self, inc, new, user, when, notes, wo_id=None):
        from app import db
        from app.blueprints.incidents.models import IncidentHistory
        db.session.add(IncidentHistory(incident_id=inc.id, user_id=user.id, action='status', from_status=inc.status,
                                       to_status=new, notes=notes, work_order_id=wo_id, created_at=when))
        self.state('incident', inc.id, inc.status, new, user, when, notes)
        inc.status = new

    def failures(self):
        from app import db
        from app.blueprints.incidents.models import Incident, IncidentHistory
        self.open_orders, self.closed_correctives, self.failure_log = [], [], {}
        days = 30 * self.o.months
        av = 0
        for e in self.eqs:
            last = None
            for _ in range(self._poisson(self._fail_rate(e) * self.o.months)):
                spec = e.recommended_specialty or 'Mecánico'
                failure = self.rnd.choice(FAILURES.get(spec, FAILURES['Mecánico']))
                if self.o.scenario == 'critica' and last and self.rnd.random() < 0.5:
                    failure = last                    # reincidencia: misma falla
                last = failure
                created = self.ago(25) if (self.o.scenario == 'critica' and self.rnd.random() < 0.4) else self.ago(days)
                leader = self._leader_for(e)
                av += 1
                inc = Incident(number=self.code(f'AV{av:05d}'), title=failure[0], category=self._incident_category(spec),
                               description=f'{failure[0]} en {e.name}. Lo reporta producción durante el turno.',
                               priority=self.rnd.choices(['low', 'medium', 'high', 'critical'], weights=(2, 5, 3, 1))[0],
                               equipment_id=e.id, location=e.plant_section, reported_by_id=leader.id,
                               affects_production=self.rnd.random() < 0.55, safety_risk=self.rnd.random() < 0.08,
                               status='new', created_at=created)
                db.session.add(inc)
                db.session.flush()
                self.count('avisos')
                db.session.add(IncidentHistory(incident_id=inc.id, user_id=leader.id, action='created', to_status='new',
                                               notes='Aviso levantado por producción', created_at=created))
                self.state('incident', inc.id, None, 'new', leader, created, 'Aviso levantado por producción')
                recent = created > self.now - timedelta(days=4)
                roll = self.rnd.random()
                if recent and roll < 0.45:            # todavía sin atender
                    if roll < 0.2:
                        self._inc_step(inc, 'review', self.sup, created + timedelta(hours=1), 'Se revisa con el líder de línea')
                    continue
                if roll < 0.07:                        # duplicado o no procede
                    self._inc_step(inc, 'discarded', self.sup, created + timedelta(hours=2), 'Duplicado de otro aviso')
                    inc.closed_by_id, inc.closed_at = self.sup.id, created + timedelta(hours=2)
                    inc.resolution = 'Duplicado: ya se atendía con otra orden.'
                    self.count('avisos descartados')
                    continue
                if roll < 0.14:                        # se resolvió en sitio sin OT
                    self._inc_step(inc, 'closed', self.sup, created + timedelta(hours=3), 'Ajuste menor en sitio')
                    inc.closed_by_id, inc.closed_at = self.sup.id, created + timedelta(hours=3)
                    inc.resolution = 'Se ajustó en sitio; no requirió orden de trabajo.'
                    self.count('avisos cerrados sin OT')
                    continue
                if self.rnd.random() < 0.4:
                    self._inc_step(inc, 'review', self.sup, created + timedelta(minutes=30), 'Se valida con producción')
                when = created + timedelta(minutes=self.rnd.randint(40, 180))
                wo = self._corrective(e, failure, when, created_by=self.sup, source=inc)
                inc.work_order_id = wo.id
                self._inc_step(inc, 'converted', self.sup, when, f'Convertido en {wo.number}', wo.id)
                self.count('avisos convertidos en OT')
        db.session.flush()

    def _corrective(self, e, failure, created, created_by, source=None, description=None):
        """Una OT correctiva con toda su vida: asignación, inicio, material, herramientas, LOTO y cierre."""
        from app import db
        from app.models.work_order import WorkOrder
        text, cause, mechanism = failure
        priority = self.rnd.choices(['P0', 'P1', 'P2', 'P3'], weights=(1, 3, 5, 2))[0]
        due_hours = {'P0': 4, 'P1': 24, 'P2': 72, 'P3': 336}[priority]
        tech = self.rnd.choice(self.techs)
        repair = self.rnd.lognormvariate(math.log(2.5), 0.7)
        downtime = round(repair * self.rnd.uniform(0.6, 1.3), 1) if e.criticality != 'C' else round(repair * 0.3, 1)
        created = min(created, self.now - timedelta(hours=2))
        recent = created > self.now - timedelta(days=30)
        stays_open = recent and self.rnd.random() < OPEN_FRACTION[self.o.backlog] * 2.2
        wo = WorkOrder(number=self.next_ot(), equipment_id=e.id, work_type='corrective',
                       problem_description=description or (f'[{source.number}] {text}' if source else text),
                       created_by_id=created_by.id, created_at=created, detected_at=getattr(source, 'created_at', None) or created,
                       priority_level=priority, priority_due_at=created + timedelta(hours=due_hours),
                       failure_type=text, cause_category=cause, failure_mechanism=mechanism, status='open')
        db.session.add(wo)
        db.session.flush()
        self.state('work_order', wo.id, None, 'open', created_by, created, 'OT creada')
        assigned = min(created + timedelta(minutes=self.rnd.randint(10, 90)), self.now - timedelta(hours=1))
        if stays_open:
            final = self.rnd.choices(['open', 'assigned', 'in_progress', 'completed'], weights=(2, 3, 3, 1))[0]
            if final != 'open':
                wo.assigned_to_id, wo.assigned_at, wo.status = tech.id, assigned, 'assigned'
                self.state('work_order', wo.id, 'open', 'assigned', self.sup, assigned, f'Asignada a {tech.full_name}')
            if final in ('in_progress', 'completed'):
                wo.start_date, wo.status = min(assigned + timedelta(minutes=40), self.now - timedelta(minutes=20)), 'in_progress'
                self.state('work_order', wo.id, 'assigned', 'in_progress', tech, wo.start_date, 'Inicio de trabajos')
                self._lockout(wo, e, tech, wo.start_date, None)
            if final == 'completed':
                wo.completion_date = max(min(wo.start_date + timedelta(hours=repair), self.now - timedelta(minutes=5)), wo.start_date)
                wo.status = 'completed'
                wo.work_performed = 'Trabajo terminado; falta la validación del supervisor.'
                self.state('work_order', wo.id, 'in_progress', 'completed', tech, wo.completion_date, 'Terminada')
            if self.o.inventario == 'bajo' and self.rnd.random() < 0.6:
                wo.pending_reason = 'repuesto'
            elif self.rnd.random() < 0.2:
                wo.pending_reason = 'parada'
            self.open_orders.append(wo)
            self.count('órdenes abiertas')
            return wo
        start = assigned + timedelta(hours=self.rnd.uniform(0.2, due_hours * (0.3 if self.o.backlog == 'bajo' else 0.9)))
        end = min(start + timedelta(hours=repair), self.now - timedelta(minutes=30))
        start = max(min(start, end - timedelta(minutes=20)), assigned)
        end = max(end, start + timedelta(minutes=10))
        closed = max(min(end + timedelta(hours=self.rnd.uniform(1, 30)), self.now - timedelta(minutes=1)), end)
        wo.assigned_to_id, wo.assigned_at = tech.id, assigned
        wo.start_date, wo.completion_date = start, end
        wo.closed_at, wo.closed_by_id, wo.status = closed, self.boss.id, 'closed'
        wo.back_in_service_at = end
        wo.downtime_hours = downtime
        if self.rnd.random() < 0.85:             # horas hombre: a veces trabajan dos técnicos
            wo.labor_hours = round(repair * self.rnd.choice((1, 1, 1, 2)) * self.rnd.uniform(0.9, 1.2), 2)
        wo.completion_state = 'total' if self.rnd.random() > 0.08 else 'parcial'
        wo.work_performed = self.rnd.choice(['Se cambió la pieza dañada y se probó el equipo en operación.',
                                             'Se ajustó, se limpió y se verificó con el operador.',
                                             'Se reparó la falla y se dejó en observación un turno.'])
        wo.root_cause = {'mantenimiento': 'Falta de inspección a tiempo', 'material': 'Pieza al final de su vida útil',
                         'operacion': 'Ajuste incorrecto en el cambio de modelo', 'externa': 'Variación del suministro'}[cause]
        for old, new, who, when, why in (('open', 'assigned', self.sup, assigned, f'Asignada a {tech.full_name}'),
                                         ('assigned', 'in_progress', tech, start, 'Inicio de trabajos'),
                                         ('in_progress', 'completed', tech, end, 'Trabajo terminado'),
                                         ('completed', 'closed', self.boss, closed, 'Validada y cerrada')):
            self.state('work_order', wo.id, old, new, who, when, why)
        parts = self.parts_by_cat.get(e.category, [])
        if parts and self.rnd.random() < 0.7:
            used = self.rnd.sample(parts, k=min(len(parts), self.rnd.choice((1, 1, 2))))
            for part in used:
                self.consume(part, self.rnd.choice((1, 1, 2)), max(end - timedelta(minutes=15), start), wo, e.id, tech, 'corrective')
            wo.parts_used = ', '.join(p.name for p in used)
        if self.rnd.random() < 0.5:
            self._tool_use(wo, tech, start, end)
        if e.category in ('Prensa', 'Inyectora', 'Tablero eléctrico', 'Subestación', 'Robot') or self.rnd.random() < 0.25:
            self._lockout(wo, e, tech, start, end)
        self.closed_correctives.append(wo)
        self.failure_log.setdefault(e.id, []).append((wo, text))
        self.count('órdenes cerradas')
        return wo

    def _tool_use(self, wo, tech, start, end):
        from app import db
        from app.blueprints.tools.models import ToolUsage
        tool = self.rnd.choice(self.tool_list)
        db.session.add(ToolUsage(tool_id=tool.id, user_id=tech.id, usage_type='checkout', quantity=1, work_order_id=wo.id,
                                 notes=f'Préstamo para {wo.number}', returned_at=end, returned_condition='ok', created_at=start))
        self.count('préstamos de herramienta')

    def _lockout(self, wo, e, tech, start, end):
        from app import db
        from app.blueprints.safety.models import SafetyLockout
        proc = self.procedures[1] if e.category in ('Prensa', 'Inyectora') else self.procedures[0]
        db.session.add(SafetyLockout(context_type='work_order', context_key=f'wo:{wo.id}', equipment_id=e.id, user_id=tech.id,
                                     status='released' if end else 'applied', procedure_ids=str(proc.id),
                                     steps_confirmed=json.dumps({str(proc.id): list(range(len(proc.steps.splitlines())))}),
                                     lock_numbers=f'C-{self.rnd.randint(1, 40):02d}', applied_at=start, released_at=end,
                                     release_notes='Equipo probado y entregado a producción' if end else None, work_order_id=wo.id))
        self.count('bloqueos LOTO')

    def direct_orders(self):
        """OT levantadas directo por mantenimiento (rondas de inspección), sin aviso previo."""
        n = max(3, int(len(self.eqs) * self.o.months * 0.12))
        for _ in range(n):
            e = self.rnd.choice(self.eqs)
            failure = self.rnd.choice(FAILURES.get(e.recommended_specialty or 'Mecánico', FAILURES['Mecánico']))
            self._corrective(e, failure, self.ago(30 * self.o.months), created_by=self.staff['planeador'],
                             description=f'Hallazgo en ronda de inspección: {failure[0].lower()}')
            self.count('OT por inspección')

    def reservations(self):
        from app import db
        from app.blueprints.spare_parts.reservations import MaterialReservation
        by_id = {e.id: e for e in self.eqs}
        for wo in [o for o in self.open_orders if o.pending_reason == 'repuesto']:
            e = by_id.get(wo.equipment_id)
            options = self.parts_by_cat.get(e.category, []) if e else []
            if not options:
                continue
            db.session.add(MaterialReservation(spare_part_id=self.rnd.choice(options).id, work_order_id=wo.id,
                                               quantity=self.rnd.choice((1, 2, 3)), note='Material para la orden (ejemplo)',
                                               created_by_id=self.boss.id))
            self.count('reservas de material')
        db.session.flush()

    # --- servicios externos (otras monedas, algunos con su OT) -----------------------------------------
    def external_services(self):
        from app import db
        from app.blueprints.external_services.models import ExternalService, ExternalServiceHistory
        from app.models.work_order import WorkOrder
        n = max(4, int(self.o.months * {'pequena': 1.5, 'mediana': 2.5, 'grande': 4}[self.o.size]))
        for i in range(1, n + 1):
            name, currency, spec, (low, high) = self.rnd.choice(PROVIDERS)
            if currency not in self.rate:
                currency = self.cur
            e = self.rnd.choice([x for x in self.eqs if (x.recommended_specialty or 'Mecánico') == spec] or self.eqs)
            job = self.rnd.choice(EXTERNAL_JOBS.get(spec, EXTERNAL_JOBS['Mecánico']))
            start = self.ago(30 * self.o.months, 2)
            end = start + timedelta(days=self.rnd.randint(1, 12))
            finished = end < self.now - timedelta(days=1) and self.rnd.random() < 0.85
            cost = round(self.rnd.uniform(low, high), 2)
            rate = self.rate.get(currency, 1.0)
            svc = ExternalService(code=self.code(f'SE{i:04d}'), title=f'{job} — {e.name}'[:200], provider_name=name,
                                  provider_contact=f'servicio@{name.split()[0].lower()}.ejemplo.invalid',
                                  description=f'{job}. Cotización y factura en {currency}.', cost=Decimal(str(cost)),
                                  currency_code=currency, exchange_rate_to_base=Decimal(str(rate)),
                                  base_amount=Decimal(str(round(cost * rate, 2))), start_date=start,
                                  end_date=end if finished else None, affects_ram=self.rnd.random() < 0.6, equipment_id=e.id,
                                  status='finalizado' if finished else 'en_proceso', created_by_id=self.sup.id, created_at=start)
            related = [w for w, _ in self.failure_log.get(e.id, []) if w.created_at <= start]
            link = self.rnd.random()
            if related and link < 0.45:                          # apoyo a una OT correctiva que ya existía
                svc.work_order_id = related[-1].id
                self.count('servicios ligados a OT existente')
            elif link < 0.8:                                     # el servicio genera su propia OT
                wo = WorkOrder(number=self.next_ot(), equipment_id=e.id, work_type='corrective',
                               problem_description=f'Servicio externo {svc.code}: {job}', created_by_id=self.sup.id,
                               created_at=start, root_cause=f'Servicio externo contratado (Proveedor: {name})',
                               status='closed' if finished else 'in_progress', start_date=start,
                               assigned_to_id=self.rnd.choice(self.techs).id, assigned_at=start)
                if finished:
                    wo.completion_date = end
                    wo.closed_at, wo.closed_by_id = end + timedelta(hours=2), self.boss.id
                    wo.downtime_hours = round((end - start).total_seconds() / 3600 * 0.3, 1)
                    wo.work_performed = f'Trabajo realizado por {name}.'
                    wo.completion_state = 'total'
                db.session.add(wo)
                db.session.flush()
                self.state('work_order', wo.id, None, 'in_progress', self.sup, start, 'OT generada por servicio externo')
                if finished:
                    self.state('work_order', wo.id, 'in_progress', 'closed', self.boss, end + timedelta(hours=2), 'Servicio terminado')
                svc.work_order_id, svc.work_order_generated = wo.id, True
                self.count('OT generadas por servicio externo')
            db.session.add(svc)
            db.session.flush()
            db.session.add(ExternalServiceHistory(service_id=svc.id, user_id=self.sup.id, action='create', created_at=start))
            if finished:
                db.session.add(ExternalServiceHistory(service_id=svc.id, user_id=self.sup.id, action='update', field_name='status',
                                                      old_value='en_proceso', new_value='finalizado', created_at=end))
            self.count('servicios externos')
            self.count(f'servicios en {currency}')
        db.session.flush()

    # --- producción y operadores ----------------------------------------------------------------------
    def line_stops(self):
        from app import db
        from app.blueprints.line_stops.models import LineStop, LineStopStatus
        per_month = STOPS_PER_MONTH[self.o.paros] * len(self.lines) / 3.0
        for _ in range(self._poisson(per_month * self.o.months)):
            line = self.lines[0] if (self.o.scenario == 'critica' and self.rnd.random() < 0.6) else self.rnd.choice(self.lines)
            started = self.ago(30 * self.o.months)
            minutes = self.rnd.lognormvariate(math.log(35), 0.8)
            status = self.rnd.choices([LineStopStatus.RESOLVED, LineStopStatus.DISCARDED, LineStopStatus.CONFIRMED],
                                      weights=(8, 1, 1 if started < self.now - timedelta(days=2) else 4))[0]
            leader = self.leaders[self.lines.index(line) % len(self.leaders)]
            stop = LineStop(area=line.name, area_id=self.areas[line.id].id, started_by_id=leader.id, started_at=started,
                            initial_comment=self.rnd.choice(['Equipo detenido por alarma', 'Falta de aire comprimido',
                                                             'Atasco en transportador', 'Falla de calidad, se detiene la línea']),
                            status=status)
            if status != LineStopStatus.PENDING:
                stop.supervisor_decision = status != LineStopStatus.DISCARDED
                stop.supervisor_id, stop.supervisor_decided_at = self.sup.id, started + timedelta(minutes=5)
            if status == LineStopStatus.RESOLVED:
                stop.resolved_at = min(started + timedelta(minutes=minutes), self.now)
                stop.resolved_by_id = self.rnd.choice(self.techs).id
                near = [w for w in self.closed_correctives if abs((w.created_at - started).total_seconds()) < 86400]
                stop.resolution_comment = (f'Se restableció la operación. Ver {near[0].number}.' if near and self.rnd.random() < 0.6
                                           else 'Se restableció la operación.')
                stop.total_duration_seconds = int((stop.resolved_at - started).total_seconds())
                stop.downtime_hours = round(stop.total_duration_seconds / 3600.0, 2)
            db.session.add(stop)
            self.count('paros de línea')
        db.session.flush()

    def autonomous(self):
        """Mantenimiento autónomo: tareas de operador por equipo y su registro diario o semanal."""
        from app import db
        from app.blueprints.autonomous.models import AutonomousActivity, AutonomousExecution
        history_days = min(30 * self.o.months, 90)
        p_done = {'alto': 0.95, 'medio': 0.8, 'bajo': 0.6}[self.o.cumplimiento]
        for e in self.eqs:
            for name in AUTONOMOUS.get(e.category, [])[:2]:
                freq = 'daily' if ('Limpieza' in name or 'Purgar' in name) else 'weekly'
                act = AutonomousActivity(equipment_id=e.id, name=name, frequency_type=freq, frequency_value=1, is_active=True,
                                         description=f'Tarea de operador para {e.name}', instructions='Registrar al inicio del turno.')
                db.session.add(act)
                db.session.flush()
                self.count('tareas de autónomo')
                step = 1 if freq == 'daily' else 7
                day = self.now.date() - timedelta(days=history_days)
                rows = []
                while day <= self.now.date():
                    if day.weekday() < 6 and self.rnd.random() < p_done:
                        ok = self.rnd.random() > 0.06
                        rows.append(AutonomousExecution(activity_id=act.id, executed_date=day,
                                                        responsible_id=self.rnd.choice(self.operators).id,
                                                        verified_by_id=self._leader_for(e).id, compliance=ok,
                                                        comments=None if ok else 'Se encontró anomalía; se levantó aviso.'))
                    day += timedelta(days=step)
                db.session.add_all(rows)
                self.count('registros de autónomo', len(rows))
        db.session.flush()

    def readings(self):
        """Horómetro mensual de cada equipo."""
        from app import db
        from app.models.equipment_reading import EquipmentReading
        for e in self.eqs:
            hours = float(self.rnd.randint(8000, 40000))
            day = self.start
            while day < self.now:
                hours += (e.daily_operating_hours or 16) * 30 * self.rnd.uniform(0.85, 1.0)
                db.session.add(EquipmentReading(equipment_id=e.id, reading_value=round(hours, 1), reading_date=day,
                                                operator_id=self.rnd.choice(self.operators).id, notes='Lectura de horómetro'))
                self.count('lecturas de horómetro')
                day += timedelta(days=30)
        db.session.flush()

    # --- personal, tiempo operativo y muestreos ---------------------------------------------------------
    def payroll(self):
        """Sueldos del personal de mantenimiento (con un aumento a la mitad de la historia para la mitad)."""
        from app import db
        from app.models.personnel import PayrollRate
        factor = 1.0 if self.cur == 'MXN' else 1 / 18.0
        people = [(u, 'Técnico de mantenimiento', self.rnd.randint(14000, 21000)) for u in self.techs]
        people += [(self.staff['supervisor'], 'Supervisora de mantenimiento', 32000), (self.staff['planeador'], 'Planeador', 26000),
                   (self.staff['almacen'], 'Almacenista', 13500)]
        middle = self.start + (self.now - self.start) / 2
        for u, position, salary in people:
            salary = round(salary * factor, 2)
            db.session.add(PayrollRate(user_id=u.id, position=position, monthly_salary=Decimal(str(salary)), currency_code=self.cur,
                                       burden_pct=round(self.rnd.uniform(32, 40), 1), hours_per_month=192, valid_from=self.start.date(),
                                       notes='Datos de ejemplo', created_by_id=self.boss.id))
            self.count('costos de personal')
            if self.rnd.random() < 0.5:
                db.session.add(PayrollRate(user_id=u.id, position=position, monthly_salary=Decimal(str(round(salary * 1.06, 2))),
                                           currency_code=self.cur, burden_pct=36.0, hours_per_month=192, valid_from=middle.date(),
                                           notes='Aumento anual (ejemplo)', created_by_id=self.boss.id))
                self.count('costos de personal')
        db.session.flush()

    def operating_months(self):
        """Tiempo operativo de cada mes cerrado: horario, paros por falla de las OTs y algo de paro planeado."""
        from app import db
        from app.models.measurement import OperatingMonth
        from app.services.operating import default_scheduled, month_bounds
        down = {}
        for wo in self.closed_correctives:
            when = wo.completion_date or wo.created_at
            key = (wo.equipment_id, when.year, when.month)
            down[key] = down.get(key, 0.0) + float(wo.downtime_hours or 0)
        last_closed = (self.now.replace(day=1) - timedelta(days=1))
        for e in self.eqs:
            if e.criticality == 'C' and self.rnd.random() < 0.5:
                continue
            y, m = self.start.year, self.start.month
            while (y, m) <= (last_closed.year, last_closed.month):
                if (y, m) == (last_closed.year, last_closed.month) and self.rnd.random() < 0.3:
                    break                                   # el último mes queda pendiente de capturar en algunos
                sched = default_scheduled(e, y, m)
                planned = round(self.rnd.uniform(2, 10), 1)
                unplanned = round(down.get((e.id, y, m), 0.0), 1)
                operating = round(max(0.0, sched - planned - unplanned) * self.rnd.uniform(0.97, 1.0), 1)
                _, end = month_bounds(y, m)
                db.session.add(OperatingMonth(equipment_id=e.id, year=y, month=m, scheduled_hours=sched, operating_hours=operating,
                                              planned_stop_hours=planned, unplanned_stop_hours=unplanned,
                                              source=self.rnd.choice(('manual', 'excel', 'excel', 'horometro')),
                                              captured_by_id=self.sup.id, captured_at=min(end + timedelta(days=2), self.now)))
                self.count('meses de tiempo operativo')
                y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        db.session.flush()

    def sampling(self):
        """Muestreos con límites (como los de terminales): tomas cada dos semanas; uno se desajusta y genera su OT."""
        from app import db
        from app.models.measurement import SamplingPlan, SamplingStudy
        from app.models.work_order import WorkOrder
        from app.services import sampling as svc
        from app.services.units import find
        by_cat = {}
        for e in self.eqs:
            by_cat.setdefault(e.category, []).append(e)
        pick = lambda *cats: next((self.rnd.choice(by_cat[c]) for c in cats if by_cat.get(c)), self.rnd.choice(self.eqs))  # noqa: E731
        torque = next((t for t in self.tool_list if 'Torquímetro' in t.name), None)
        specs = [
            ('Altura de engarzado terminal 22 AWG', 'Altura de engarzado', 'mm', 0.84, 0.865, 0.89, 3, pick('Prensa'), None, 'Terminal', 0.0045, 'TCCM-22'),
            ('Fuerza de jalón terminal 18 AWG', 'Fuerza de jalón', 'N', 80.0, 95.0, 110.0, 1, pick('Prensa'), None, 'Terminal', 3.2, 'TPC-18'),
            ('Par de apriete de tornillería', 'Par de apriete', 'N·m', 9.5, 10.0, 10.5, 2, pick('Atornilladora', 'Robot'), torque, 'Lote', 0.11, 'L-'),
            ('Temperatura de molde', 'Temperatura', '°C', 180.0, 190.0, 200.0, 1, pick('Inyectora', 'Horno'), None, 'Turno', 2.0, 'Turno '),
            ('Presión de aire de trabajo', 'Presión', 'bar', 5.5, 6.0, 6.5, 2, pick('Compresor', 'Secador'), None, 'Punto de medición', 0.1, 'P'),
        ]
        drift_plan = self.rnd.randrange(len(specs))
        for i, (name, char, unit, lsl, target, usl, dec, eq, tool, ref, sigma, ref_prefix) in enumerate(specs):
            u = find(unit)
            plan = SamplingPlan(name=name, characteristic=char, unit_id=u.id if u else None, lsl=lsl, target=target, usl=usl,
                                sample_size=20, decimals=dec, equipment_id=eq.id if eq else None, tool_id=tool.id if tool else None,
                                reference_label=ref, frequency_days=14, created_by_id=self.sup.id, created_at=self.start,
                                instructions='Tomar las muestras seguidas al inicio del turno con el instrumento calibrado.')
            db.session.add(plan)
            db.session.flush()
            self.count('muestreos')
            day = self.start + timedelta(days=self.rnd.randint(1, 10))
            k = 0
            while day < self.now - timedelta(days=1):
                k += 1
                shift = 0.0
                spread = sigma
                if i == drift_plan and self.now - day < timedelta(days=60):
                    shift = (usl - target) * 0.55          # se desajustó en los últimos dos meses
                    spread = sigma * 1.4
                values = [round(self.rnd.gauss(target + shift, spread), dec + 1) for _ in range(20)]
                st = svc.stats(values, lsl, target, usl)
                tech = self.rnd.choice(self.techs)
                study = SamplingStudy(plan_id=plan.id, taken_at=day, taken_by_id=tech.id, reference=f'{ref_prefix}{k}',
                                      equipment_id=plan.equipment_id, tool_id=plan.tool_id, lsl=lsl, target=target, usl=usl,
                                      values=values, n=st['n'], mean=st['mean'], std=st['std'], min_value=st['min'], max_value=st['max'],
                                      cp=st['cp'], cpk=st['cpk'], ppm=st['ppm'], out_of_spec=st['out_of_spec'], result=st['result'],
                                      source='manual', created_at=day)
                db.session.add(study)
                if st['result'] == 'no_capaz' and plan.equipment_id and self.rnd.random() < 0.7:
                    wo = WorkOrder(number=self.next_ot(), equipment_id=plan.equipment_id, work_type='corrective', status='open',
                                   created_by_id=tech.id, created_at=day, priority_level='P2',
                                   problem_description=f'Muestreo «{name}» no capaz (Cpk {st["cpk"]:.2f}). Revisar y ajustar.')
                    db.session.add(wo)
                    db.session.flush()
                    study.work_order_id = wo.id
                    self.state('work_order', wo.id, None, 'open', tech, day, 'OT creada desde un muestreo')
                    self.open_orders.append(wo)
                    self.count('OTs por muestreo')
                self.count('tomas de muestreo')
                day += timedelta(days=14, hours=self.rnd.randint(-20, 20))
        db.session.flush()

    def process_variables(self):
        """Rondas semanales de los compresores (voltajes, corriente, presión, aceite) y verificaciones del horno contra
        un termómetro patrón (una corrida por perfil cada mes y medio, lectura cada minuto, tolerancia ±5 °C)."""
        from app import db
        from app.models.measurement import ProcessVariable
        from app.services import variables as svc
        from app.services.units import find
        compressors = [e for e in self.eqs if e.category == 'Compresor'][:2]
        for e in compressors:
            svc.create_from_preset(e, 'compresor', self.sup.id)
            vars_ = ProcessVariable.query.filter_by(equipment_id=e.id).all()
            day = self.start + timedelta(days=self.rnd.randint(0, 6), hours=8)
            while day < self.now:
                values = {}
                for v in vars_:
                    if v.frequency_days and v.frequency_days > 7 and self.rnd.random() > 0.25:
                        continue
                    lo, hi = v.min_value if v.min_value is not None else 0, v.max_value if v.max_value is not None else (v.min_value or 0) * 2 + 10
                    mid = v.target if v.target is not None else (lo + hi) / 2
                    spread = (hi - lo) / 6 or 1
                    val = self.rnd.gauss(mid, spread * (1.6 if self.rnd.random() < 0.06 else 0.7))
                    values[v.id] = round(val, v.decimals)
                saved, _ = svc.record_round(vars_, values, self.rnd.choice(self.techs).id, day, notes='Ronda semanal')
                self.count('lecturas de variables', len(saved))
                day += timedelta(days=7, hours=self.rnd.randint(-3, 3))
        ovens = [e for e in self.eqs if e.category == 'Horno'][:1]
        thermometer = next((t for t in self.tool_list if 'Multímetro' in t.name or 'termogr' in t.name.lower()), None)
        for e in ovens:
            v = ProcessVariable(equipment_id=e.id, name='Temperatura del horno contra termómetro', group_name='Verificación', mode='verificacion',
                                unit_id=(find('°C').id if find('°C') else None), min_value=-5, max_value=5, decimals=1, frequency_days=45,
                                reference_tool_id=thermometer.id if thermometer else None, context_label='Perfil', created_by_id=self.sup.id,
                                created_at=self.start)
            db.session.add(v)
            db.session.flush()
            day = self.start + timedelta(days=10, hours=7)
            profiles = ['T PROT BATT', 'T SAC DISP', 'T HORNO 1', 'T HORNO 2']
            k = 0
            while day < self.now:
                setpoint, rows, offset = 50.0, [], self.rnd.uniform(1.5, 3.5)
                for i in range(30):
                    setpoint = min(setpoint + self.rnd.uniform(3, 8) * (1 - i / 40), 245)
                    eqv = round(setpoint)
                    rows.append((70 + 60 * i, float(eqv), round(eqv + offset + self.rnd.uniform(-1.2, 1.2), 1)))
                saved, _ = svc.record_run(v, profiles[k % len(profiles)], rows, self.rnd.choice(self.techs).id, day, notes='Verificación con termómetro')
                self.count('lecturas de verificación', len(saved))
                k += 1
                day += timedelta(days=45, hours=self.rnd.randint(-30, 30))
        db.session.flush()

    # --- análisis y mejora --------------------------------------------------------------------------
    def analysis(self):
        from app import db
        from app.blueprints.metodo.models import DiagnosticEntry, FailureAnalysis
        by_id = {e.id: e for e in self.eqs}
        for e_id, items in self.failure_log.items():
            texts = [t for _, t in items]
            for t in sorted({t for t in texts if texts.count(t) >= 2})[:2]:
                wo = [w for w, x in items if x == t][-1]
                closed = self.rnd.random() < 0.6
                db.session.add(FailureAnalysis(work_order_id=wo.id, equipment_id=e_id, status='closed' if closed else 'draft',
                                               trigger_reason='Falla repetida', symptoms=t,
                                               narrative=f'La falla «{t.lower()}» se repitió {texts.count(t)} veces en el periodo.',
                                               causes=wo.cause_category, cause_detail=wo.root_cause,
                                               failure_mechanism=wo.failure_mechanism,
                                               measures='Agregar inspección al plan y capacitar al operador.' if closed else None,
                                               created_by_id=self.sup.id, created_at=wo.closed_at,
                                               closed_by_id=self.sup.id if closed else None,
                                               closed_at=wo.closed_at + timedelta(days=3) if closed else None))
                self.count('análisis de falla')
        for wo in self.rnd.sample(self.closed_correctives, k=min(len(self.closed_correctives), 25)):
            e = by_id.get(wo.equipment_id)
            db.session.add(DiagnosticEntry(equipment_id=wo.equipment_id, family=e.category if e else None,
                                           symptom=wo.failure_type or 'Falla', cause=wo.root_cause, solution=wo.work_performed,
                                           source_work_order_id=wo.id, is_active=True, created_by_id=self.sup.id))
            self.count('lecciones de diagnóstico')
        db.session.flush()

    def rcm(self):
        from app import db
        from app.blueprints.reliability.models import AssetFunction, FailureMode, FunctionalFailure
        for e in [x for x in self.eqs if x.criticality == 'A'][:4]:
            fn = AssetFunction(equipment_id=e.id, description=f'Operar {e.name.lower()} a la capacidad nominal sin paros',
                               standard='Disponibilidad ≥ 95 %', created_by_id=self.sup.id)
            db.session.add(fn)
            db.session.flush()
            ff = FunctionalFailure(function_id=fn.id, description='No opera o se detiene durante el turno')
            db.session.add(ff)
            db.session.flush()
            comp = self.components.get(e.id)
            for text, cause, _ in FAILURES.get(e.recommended_specialty or 'Mecánico', FAILURES['Mecánico'])[:3]:
                db.session.add(FailureMode(failure_id=ff.id, component_id=comp.id if comp else None, mode=text, cause=cause,
                                           effect='Paro de línea', consequence='operacional', severity=self.rnd.randint(5, 9),
                                           occurrence=self.rnd.randint(3, 7), detectability=self.rnd.randint(2, 6),
                                           task_type=self.rnd.choice(['condicion', 'sistematico']), task=f'Inspeccionar: {text.lower()}',
                                           frequency='Mensual', specialty=e.recommended_specialty,
                                           status=self.rnd.choice(['borrador', 'revision', 'validado']), source='ejemplo',
                                           created_by_id=self.sup.id))
                self.count('modos de falla (RCM)')
            self.count('funciones (RCM)')
        db.session.flush()

    def windows(self):
        from app import db
        from app.blueprints.metodo.models import MaintenanceWindow
        for k in range(-3, 3):
            start = (self.now + timedelta(days=14 * k)).replace(hour=6, minute=0, second=0)
            line = self.rnd.choice(self.lines)
            db.session.add(MaintenanceWindow(title=f'Paro programado {line.name}', area=line.name, starts_at=start,
                                             ends_at=start + timedelta(hours=8), status='done' if k < 0 else 'planned',
                                             notes='Ventana para trabajos que requieren línea parada', created_by_id=self.sup.id))
            self.count('ventanas de paro')
        db.session.flush()

    def minutes(self):
        from app import db
        from app.blueprints.minutes.models import Minute, MinuteParticipant, MinuteTask, TaskResponsible
        topics = ['Revisión de indicadores del mes', 'Fallas repetidas y acciones', 'Plan de paro programado',
                  'Inventario crítico y compras', 'Seguridad en trabajos de mantenimiento']
        tasks = ['Revisar causa raíz de la falla repetida', 'Cotizar refacciones críticas', 'Actualizar plan preventivo',
                 'Capacitar a operadores en autónomo', 'Programar termografía', 'Cerrar órdenes pendientes de validar']
        date_only = getattr(MinuteTask.__table__.c.due_date.type, 'python_type', None) is date
        for m in range(min(self.o.months, 12)):
            meeting = (self.now - timedelta(days=30 * m + 3)).replace(hour=9, minute=0, second=0)
            closed = m > 0
            minute = Minute(title=f'Junta mensual de mantenimiento {meeting:%m/%Y}', topic=self.rnd.choice(topics),
                            description='Acuerdos de la reunión de mantenimiento y producción.', meeting_date=meeting,
                            status='closed' if closed else 'open', created_by_id=self.sup.id, created_at=meeting,
                            closed_at=meeting + timedelta(days=20) if closed else None,
                            closed_by_id=self.sup.id if closed else None)
            db.session.add(minute)
            db.session.flush()
            for u in [self.sup, self.staff['planeador']] + self.techs[:2] + self.leaders[:1]:
                db.session.add(MinuteParticipant(minute_id=minute.id, user_id=u.id, joined_at=meeting))
            for t in range(self.rnd.randint(3, 5)):
                done = closed or self.rnd.random() < 0.3
                due = meeting + timedelta(days=self.rnd.randint(5, 25))
                task = MinuteTask(minute_id=minute.id, description=self.rnd.choice(tasks), due_date=due.date() if date_only else due,
                                  order=t, status='completed' if done else 'pending',
                                  progress=100 if done else self.rnd.choice((0, 25, 50)), created_at=meeting,
                                  completed_at=meeting + timedelta(days=10) if done else None)
                db.session.add(task)
                db.session.flush()
                db.session.add(TaskResponsible(task_id=task.id, user_id=self.rnd.choice(self.techs + [self.staff['planeador']]).id))
                self.count('tareas de minuta')
            self.count('minutas')
        db.session.flush()

    # --- 2.15: maestros, capacidad, compras y presupuesto ----------------------------------------------
    def masters_v215(self):
        """Proveedores ligados, modos de falla, horas por técnico, capacidad, kits, compras y presupuesto."""
        from collections import OrderedDict
        from app import db
        from app.blueprints.external_services.models import ExternalService
        from app.blueprints.spare_parts.models import SparePart
        from app.models.personnel import WorkOrderLabor
        from app.models.purchasing import Budget, KitItem, PurchaseOrder, PurchaseOrderLine, SparePartKit
        from app.models.supplier import Supplier
        from app.services.masters import failure_modes, fold, seed_failure_modes

        # Proveedores: un maestro a partir de los nombres ya escritos (los textos se conservan)
        names = OrderedDict()
        parts = SparePart.query.filter(SparePart.code.like(f'{self.p}%')).all()
        services = ExternalService.query.filter(ExternalService.code.like(f'{self.p}%')).all()
        for t in [p.supplier for p in parts] + [x.provider_name for x in services]:
            if t and fold(t) not in names:
                names[fold(t)] = t.strip()
        by_key = {}
        for i, (key, name) in enumerate(names.items(), 1):
            sup = Supplier(code=self.code(f'PRV{i:03d}'), name=name[:200], lead_time_days=self.rnd.choice((2, 3, 5, 7, 10, 15)),
                           supplies='Refacciones y servicio', currency_code=self.cur, notes='Datos de ejemplo')
            db.session.add(sup)
            by_key[key] = sup
            self.count('proveedores')
        db.session.flush()
        for p in parts:
            if p.supplier and fold(p.supplier) in by_key:
                p.supplier_id = by_key[fold(p.supplier)].id
        for x in services:
            if x.provider_name and fold(x.provider_name) in by_key:
                x.supplier_id = by_key[fold(x.provider_name)].id

        # Modos de falla en los correctivos cerrados
        seed_failure_modes()
        modes = failure_modes()
        if modes:
            for wo in self.closed_correctives:
                if self.rnd.random() < 0.8:
                    wo.failure_mode_id = self.rnd.choice(modes).id

        # Capacidad: turno, especialidad y horas disponibles; duración estimada de las gamas
        for i, u in enumerate(self.techs):
            u.shift = ('Matutino', 'Vespertino', 'Nocturno')[i % 3]
            u.weekly_hours = 48
            u.skills = self.rnd.choice(('Mecánica, lubricación', 'Eléctrica, control', 'Neumática, hidráulica', 'Eléctrica, PLC'))
        for g in self.groups:
            g.estimated_minutes = self.rnd.choice((30, 45, 60, 90, 120))
        for wo in self.open_orders:
            if wo.work_type == 'corrective' and wo.estimated_hours is None:
                wo.estimated_hours = self.rnd.choice((1, 2, 2, 3, 4, 6))

        # Horas por técnico en los correctivos recientes (dos personas en los grandes)
        recent = sorted([w for w in self.closed_correctives if w.labor_hours], key=lambda w: w.created_at)[-25:]
        for wo in recent:
            people = [wo.assigned_to_id] if wo.assigned_to_id else []
            if float(wo.labor_hours) > 3 and len(self.techs) > 1:
                other = self.rnd.choice([t for t in self.techs if t.id != wo.assigned_to_id])
                people.append(other.id)
            if not people:
                continue
            share = round(float(wo.labor_hours) / len(people), 2)
            day = (wo.start_date or wo.created_at).date()
            for uid in people:
                db.session.add(WorkOrderLabor(work_order_id=wo.id, user_id=uid, work_date=day, hours=share,
                                              overtime=self.rnd.random() < 0.15, notes='Datos de ejemplo', created_by_id=self.boss.id))
                self.count('horas por técnico')

        # Kits de refacciones por tipo de equipo
        k = 0
        for cat, plist in list(self.parts_by_cat.items())[:4]:
            if len(plist) < 2:
                continue
            k += 1
            kit = SparePartKit(code=self.code(f'KIT{k:02d}'), name=f'Kit de mantenimiento mayor — {cat}', description='Datos de ejemplo')
            for part in plist[:3]:
                kit.items.append(KitItem(spare_part_id=part.id, quantity=self.rnd.choice((1, 2))))
            db.session.add(kit)
            self.count('kits')

        # Compras: una solicitada con lo que está bajo mínimo, una ordenada y un borrador
        sups = list(by_key.values())
        low = [p for p in self.low_parts][:6]
        plans = [('solicitada', low[:3]), ('ordenada', low[3:5]), ('borrador', low[5:6])]
        for i, (status, items) in enumerate(plans, 1):
            if not items:
                continue
            po = PurchaseOrder(number=self.code(f'OC{i:04d}'), status=status, currency_code=self.cur,
                               supplier_id=self.rnd.choice(sups).id if sups else None, requested_by_id=self.boss.id,
                               expected_date=(self.now + timedelta(days=self.rnd.randint(3, 15))).date(), notes='Datos de ejemplo',
                               created_at=self.now - timedelta(days=self.rnd.randint(1, 6)))
            if status == 'ordenada':
                po.ordered_at = po.created_at + timedelta(hours=4)
            for part in items:
                po.lines.append(PurchaseOrderLine(spare_part_id=part.id, quantity=self.rnd.choice((2, 4, 6)), unit_price=part.unit_price))
            db.session.add(po)
            self.count('órdenes de compra')

        # Presupuesto del año: total de la planta y por rubro
        factor = 1.0 if self.cur == 'MXN' else 1 / 18.0
        base = {'pequena': 350000, 'mediana': 900000, 'grande': 2200000}[self.o.size] * factor
        year = self.now.year
        for rubro, share in (('total', 1.0), ('parts', 0.45), ('external', 0.3), ('labor', 0.25)):
            db.session.add(Budget(year=year, scope='total', rubro=rubro, amount=Decimal(str(round(base * share, 2))),
                                  currency_code=self.cur, notes='Datos de ejemplo', created_by_id=self.boss.id))
            self.count('presupuestos')
        db.session.flush()
