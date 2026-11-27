"""Gamas de mantenimiento preventivo (en la base: ``FrequencyGroup``).

Una gama es el paquete de tareas que se hacen juntas porque comparten frecuencia, especialidad y condición del
equipo (en marcha o con paro). Se aplica a uno o varios equipos; cada equipo lleva su propia fecha y genera su
propia orden. Por eso NO se clona una gama por equipo: se le agregan equipos. Este módulo evita crear gamas con
el mismo nombre y une las que ya se repitieron (con respaldo previo y sin borrar historia).
"""
from app import db
from app.core.catalogs import fold


def same_name(name, exclude_id=None):
    """Gama activa que ya se llama igual (sin distinguir mayúsculas, acentos ni espacios)."""
    from app.models.frequency_group import FrequencyGroup
    target = fold(name)
    for g in FrequencyGroup.query.filter_by(is_active=True):
        if g.id != exclude_id and fold(g.name) == target:
            return g
    return None


def similar(freq_type, freq_value, specialty, equipment_ids, exclude_id=None):
    """Gamas activas con la misma frecuencia y especialidad que ya cubren alguno de esos equipos."""
    from app.models.frequency_group import FrequencyGroup
    ids = set(equipment_ids or [])
    out = []
    for g in FrequencyGroup.query.filter_by(is_active=True, freq_type=freq_type, freq_value=freq_value):
        if g.id == exclude_id or (specialty and g.specialty and g.specialty != specialty):
            continue
        if ids & {e.id for e in g.equipments}:
            out.append(g)
    return out


def suggest_name(category, freq_type, freq_value, specialty):
    from app.models.frequency_group import FrequencyGroup
    probe = FrequencyGroup(freq_type=freq_type, freq_value=freq_value, specialty=specialty)
    parts = [probe.frequency_label]
    if probe.specialty_label:
        parts.append(probe.specialty_label.split(' /')[0].lower())
    if category:
        parts.append(f'de {category.lower()}')
    return ' '.join(['Gama'] + parts)


def duplicates():
    """[[gama, gama, …]] activas que se llaman igual; la primera es la más antigua (la que se conserva)."""
    from app.models.frequency_group import FrequencyGroup
    groups = {}
    for g in FrequencyGroup.query.filter_by(is_active=True).order_by(FrequencyGroup.id):
        groups.setdefault(fold(g.name), []).append(g)
    return [items for items in groups.values() if len(items) > 1]


def merge(keeper, others, user):
    """Une ``others`` en ``keeper``: pasa sus equipos y programas (con su última y próxima fecha) y las tareas que
    falten; las otras quedan inactivas («obsoleto») con su historia intacta. Antes guarda un respaldo."""
    from app.core import backup
    from app.core.access import audit
    from app.models.preventive_activity import PreventiveActivity
    from app.models.preventive_schedule import PreventiveSchedule
    from app.services import schedule_service
    others = [g for g in others if g.id != keeper.id]
    if not others:
        return 0, None
    backup_name = backup.create_backup('pre-unir-gamas', user, include_files=False,
                                       notes=f'Antes de unir {len(others)} gama(s) en «{keeper.name}»')
    keeper_tasks = {fold(a.name) for a in keeper.activities if a.is_active}
    moved = 0
    for g in others:
        for act in [a for a in g.activities if a.is_active]:
            if fold(act.name) not in keeper_tasks:
                db.session.add(PreventiveActivity(group_id=keeper.id, name=act.name, description=act.description,
                                                  instructions=act.instructions, requires_shutdown=act.requires_shutdown,
                                                  measure_unit_id=act.measure_unit_id, measure_min=act.measure_min,
                                                  measure_max=act.measure_max, photo_required=act.photo_required,
                                                  freq_type=keeper.freq_type, freq_value=keeper.freq_value,
                                                  responsible_role=keeper.responsible_role, is_active=True))
                keeper_tasks.add(fold(act.name))
        have = {s.equipment_id for s in PreventiveSchedule.query.filter_by(group_id=keeper.id)}
        for equipment in list(g.equipments):
            if equipment not in keeper.equipments:
                keeper.equipments.append(equipment)
                moved += 1
            if equipment.id not in have:
                # el programa del equipo se pasa tal cual: conserva su última ejecución y su próxima fecha
                for s in PreventiveSchedule.query.filter_by(group_id=g.id, equipment_id=equipment.id):
                    s.group_id = keeper.id
                have.add(equipment.id)
        g.is_active = False
        g.plan_status = 'obsoleto'
        g.description = ((g.description or '') + f'\n[Unida a la gama #{keeper.id} «{keeper.name}»]').strip()
    db.session.flush()
    schedule_service.sync_group_schedules(keeper, commit=False)
    db.session.commit()
    audit('preventive', f'Gamas unidas en «{keeper.name}»',
          f'{", ".join(f"#{g.id}" for g in others)}; {moved} equipo(s) agregados; respaldo {backup_name}', user)
    return moved, backup_name
