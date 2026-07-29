#!/usr/bin/env python
"""
Script de diagnóstico simple para el módulo de mantenimiento preventivo.
Ejecutar dentro del contenedor con: python test_preventive.py
"""

import sys
import os
from datetime import datetime, timedelta

# ============================================================
# AGREGAR APP AL PATH
# ============================================================
sys.path.insert(0, '/app')

# ============================================================
# IMPORTAR APLICACIÓN
# ============================================================
from app import create_app, db
from app.models.preventive_schedule import PreventiveSchedule, ScheduleHistory
from app.models.frequency_group import FrequencyGroup


# ============================================================
# FUNCIONES DE PRINT
# ============================================================
def print_section(title):
    print(f"\n{'═' * 60}")
    print(f"  {title}")
    print(f"{'═' * 60}")


def print_subsection(title):
    print(f"\n─── {title} ───")


def print_success(msg):
    print(f"✅ {msg}")


def print_error(msg):
    print(f"❌ {msg}")


def print_info(msg):
    print(f"ℹ️ {msg}")


def print_debug(msg):
    print(f"🔍 {msg}")


# ============================================================
# FUNCIÓN PRINCIPAL
# ============================================================
def run_diagnostics():
    print_section("DIAGNÓSTICO DEL MÓDULO PREVENTIVO")

    app = create_app()
    with app.app_context():
        print_success("Contexto de Flask cargado correctamente.\n")

        # ============================================================
        # 1. CONSULTAR SCHEDULES
        # ============================================================
        print_subsection("1. Todos los schedules (últimos 10)")

        schedules = PreventiveSchedule.query.filter(
            PreventiveSchedule.next_due_date.isnot(None)
        ).order_by(PreventiveSchedule.id.desc()).limit(10).all()

        if schedules:
            print(
                f"{'ID':<4} {'Grupo':<25} {'Equipo':<20} {'Última ejecución':<20} {'Próxima fecha':<20} {'Estado':<10}")
            print("-" * 100)
            for s in schedules:
                grupo = s.group.name[:20] if s.group and s.group.name else "N/A"
                equipo = s.equipment.code[:15] if s.equipment and s.equipment.code else "N/A"
                last_exec = s.last_execution_date.strftime(
                    '%d/%m/%Y %H:%M') if s.last_execution_date else "No registrada"
                next_due = s.next_due_date.strftime('%d/%m/%Y %H:%M') if s.next_due_date else "N/A"
                status = s.status[:10] if s.status else "N/A"
                print(f"{s.id:<4} {grupo:<25} {equipo:<20} {last_exec:<20} {next_due:<20} {status:<10}")
        else:
            print_info("No hay schedules con fecha programada.")

        # ============================================================
        # 2. VERIFICAR EL SCHEDULE DEL GRUPO SEMANAL
        # ============================================================
        print_subsection("2. Schedule del grupo 'Mantenimiento Semanal'")

        weekly_group = FrequencyGroup.query.filter(FrequencyGroup.name.like('%Semanal%')).first()
        if weekly_group:
            print_info(f"Grupo encontrado: {weekly_group.name} (ID: {weekly_group.id})")
            schedule = PreventiveSchedule.query.filter_by(group_id=weekly_group.id).first()
            if schedule:
                print_info(f"Schedule ID: {schedule.id}")
                print_info(f"→ Última ejecución (BD): {schedule.last_execution_date}")
                print_info(f"→ Próxima fecha (BD): {schedule.next_due_date}")
                print_info(f"→ Estado: {schedule.status}")

                # Verificar si el objeto está desactualizado
                db.session.refresh(schedule)
                print_debug("Después de refresh:")
                print_info(f"→ Última ejecución: {schedule.last_execution_date}")
                print_info(f"→ Próxima fecha: {schedule.next_due_date}")

                if schedule.last_execution_date:
                    print_success(
                        f"Fecha de última ejecución: {schedule.last_execution_date.strftime('%d/%m/%Y %H:%M')}")
                else:
                    print_error("No hay fecha de última ejecución registrada.")
            else:
                print_error("No se encontró schedule para el grupo semanal.")
        else:
            print_error("No se encontró el grupo 'Mantenimiento Semanal'.")

        # ============================================================
        # 3. CONSULTAR HISTÓRICO
        # ============================================================
        print_subsection("3. Histórico de cambios (últimos 10)")

        history = ScheduleHistory.query.order_by(
            ScheduleHistory.changed_at.desc()
        ).limit(10).all()

        if history:
            print(f"{'ID':<4} {'Schedule':<8} {'Usuario':<12} {'Fecha':<20} {'Cambio'}")
            print("-" * 100)
            for h in history:
                changed_by = h.changed_by.username[:10] if h.changed_by and h.changed_by.username else "Sistema"
                fecha = h.changed_at.strftime('%d/%m/%Y %H:%M') if h.changed_at else "N/A"
                cambio = h.change_summary[:50] if hasattr(h, 'change_summary') else "Sin cambios"
                print(f"{h.id:<4} {h.schedule_id:<8} {changed_by:<12} {fecha:<20} {cambio}")
        else:
            print_info("No hay registros en el histórico.")

        # ============================================================
        # 4. VERIFICAR CONSISTENCIA
        # ============================================================
        print_subsection("4. Verificación de consistencia")

        inconsistent = []
        all_schedules = PreventiveSchedule.query.all()
        for s in all_schedules:
            if s.last_execution_date and s.next_due_date:
                recalculated = s.compute_next_due(s.last_execution_date)
                if recalculated and abs((recalculated - s.next_due_date).days) > 1:
                    inconsistent.append({
                        'id': s.id,
                        'grupo': s.group.name if s.group else 'N/A',
                        'last_exec': s.last_execution_date,
                        'next_actual': s.next_due_date,
                        'next_recalc': recalculated,
                        'diff': (s.next_due_date - recalculated).days
                    })

        if inconsistent:
            print_error(f"Se encontraron {len(inconsistent)} schedules inconsistentes:")
            for item in inconsistent:
                print(f"  ID {item['id']}: {item['grupo']} - "
                      f"Última ejec: {item['last_exec'].strftime('%d/%m/%Y')} - "
                      f"Próxima actual: {item['next_actual'].strftime('%d/%m/%Y')} - "
                      f"Próxima recalculada: {item['next_recalc'].strftime('%d/%m/%Y')} - "
                      f"Diferencia: {item['diff']} días")
        else:
            print_success("Todos los schedules son consistentes.")

        # ============================================================
        # 5. ESTADO DE CACHÉ DE SQLALCHEMY
        # ============================================================
        print_subsection("5. Estado de caché SQLAlchemy")

        if schedules:
            sample = schedules[0]
            original_date = sample.last_execution_date
            print_info(f"Schedule ID {sample.id} - Fecha antes de refresh: {original_date}")

            db.session.refresh(sample)
            after_refresh = sample.last_execution_date

            if original_date == after_refresh:
                print_success("El objeto no cambió después de refresh (no hay desactualización).")
            else:
                print_error(f"El objeto cambió después de refresh: {original_date} → {after_refresh}")
                print_info("Esto indica que había una versión obsoleta en caché.")
        else:
            print_info("No hay objetos para probar.")

        # ============================================================
        # 6. VERIFICAR ÚLTIMA EDICIÓN (si existe)
        # ============================================================
        print_subsection("6. Verificación de última edición manual")

        # Buscar el cambio más reciente en el histórico
        last_change = ScheduleHistory.query.order_by(ScheduleHistory.changed_at.desc()).first()
        if last_change:
            print_info(f"Último cambio ID: {last_change.id}")
            print_info(f"  Fecha: {last_change.changed_at}")
            print_info(f"  Usuario: {last_change.changed_by.username if last_change.changed_by else 'Sistema'}")
            print_info(f"  Cambio: {last_change.change_summary if hasattr(last_change, 'change_summary') else 'N/A'}")
        else:
            print_info("No hay cambios registrados en el histórico.")

        # ============================================================
        # 7. RECOMENDACIONES
        # ============================================================
        print_section("RECOMENDACIONES FINALES")

        print_info("🔹 Si la BD tiene la fecha correcta pero el dashboard NO:")
        print_info("   → Agregar 'db.session.refresh(schedule)' en core.py -> dashboard()")
        print_info("")
        print_info("🔹 Si el dashboard muestra la fecha correcta pero el histórico NO:")
        print_info("   → Verificar que schedule_routes.py use 'old_execution_date' y 'old_next_date'")
        print_info("")
        print_info("🔹 Para forzar recarga de todos los objetos desde BD:")
        print_info("   → db.session.expire_all()  # Invalida toda la caché")
        print_info("   → db.session.refresh(objeto)  # Para un objeto específico")


# ============================================================
# EJECUCIÓN
# ============================================================
if __name__ == "__main__":
    try:
        run_diagnostics()
    except Exception as e:
        print_error(f"Error: {e}")
        import traceback

        traceback.print_exc()