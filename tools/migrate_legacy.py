"""Migra los datos del sistema anterior (MySQL) a una base SAMI actual (SQLite) + archivos.

Uso (las credenciales se leen de un .env del sistema anterior; no se guardan en el código):

    python tools/migrate_legacy.py --env-file C:/ruta/.env.docker --host 127.0.0.1 --port 3307 \
        --uploads C:/ruta/static_uploads --uploads C:/ruta/app/static/uploads --out _build/seed

Resultado: <out>/sami.db y <out>/uploads/. Pasos:
 1. Crea el esquema actual completo (todas las tablas y columnas nuevas).
 2. Copia cada tabla que exista en ambos lados (columnas en común), respetando tipos
    (JSON, enums, fechas, decimales). Lo que ya no existe en el esquema actual se reporta.
 3. Ejecuta la inicialización idempotente: reglas nuevas, perfiles y su asignación por rol,
    miembros de Paros de línea desde responsables de área, procedimiento LOTO de plantilla,
    programas preventivos por equipo (reparte los programas antiguos por grupo).
 4. Copia los archivos subidos (fotos, evidencias, PDFs); si un archivo existe en varias
    fuentes gana la primera.
"""
import argparse
import json
import os
import shutil
import sys
from datetime import date, datetime
from decimal import Decimal

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--env-file', required=True, help='.env del sistema anterior (DB_USER, DB_PASSWORD, DB_NAME)')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=3306)
    parser.add_argument('--uploads', action='append', default=[], help='carpeta(s) de archivos subidos del sistema anterior')
    parser.add_argument('--out', required=True)
    args = parser.parse_args()

    from dotenv import dotenv_values
    legacy = dotenv_values(args.env_file)
    out = os.path.abspath(args.out)
    if os.path.exists(out):
        shutil.rmtree(out)
    os.makedirs(os.path.join(out, 'uploads'))

    # Entorno aislado para crear la base destino
    os.environ.update({'SAMI_DATA_DIR': out, 'SAMI_LOCAL_DIR': out, 'DB_ENGINE': 'sqlite', 'SCHEDULER_ENABLED': '0',
                       'DB_AUTO_CREATE': '0', 'SAMI_SQLITE_FK': '0', 'UPLOAD_FOLDER': os.path.join(out, 'uploads')})
    for key in ('DATABASE_URL', 'SQLITE_NAME'):
        os.environ.pop(key, None)

    import pymysql
    from sqlalchemy import JSON, Enum as SAEnum
    from app import create_app, db
    from config import config

    app = create_app(config['production'])
    source = pymysql.connect(host=args.host, port=args.port, user=legacy.get('DB_USER'),
                             password=legacy.get('DB_PASSWORD'), database=legacy.get('DB_NAME'), charset='utf8mb4')
    cur = source.cursor()
    cur.execute('SHOW TABLES')
    legacy_tables = {r[0] for r in cur.fetchall()}

    report = {'copied': {}, 'skipped_tables': [], 'dropped_columns': {}}
    with app.app_context():
        from app.services.bootstrap import ensure_schema
        ensure_schema()
        for table in db.metadata.sorted_tables:
            if table.name not in legacy_tables:
                continue
            cur.execute(f'SHOW COLUMNS FROM `{table.name}`')
            legacy_cols = [r[0] for r in cur.fetchall()]
            target_cols = {c.name: c for c in table.columns}
            common = [c for c in legacy_cols if c in target_cols]
            dropped = [c for c in legacy_cols if c not in target_cols]
            if dropped:
                report['dropped_columns'][table.name] = dropped
            if not common:
                continue
            cur.execute('SELECT ' + ', '.join(f'`{c}`' for c in common) + f' FROM `{table.name}`')
            rows = []
            for raw in cur.fetchall():
                row = {}
                for name, value in zip(common, raw):
                    col = target_cols[name]
                    if isinstance(col.type, JSON) and isinstance(value, (str, bytes)):
                        try:
                            value = json.loads(value)
                        except ValueError:
                            pass
                    elif isinstance(col.type, SAEnum) and col.type.enum_class is not None and isinstance(value, str):
                        enum_cls = col.type.enum_class
                        value = enum_cls[value] if value in enum_cls.__members__ else enum_cls(value)
                    row[name] = value
                rows.append(row)
            db.session.execute(table.delete())
            if rows:
                db.session.execute(table.insert(), rows)
            db.session.commit()
            report['copied'][table.name] = len(rows)
        report['skipped_tables'] = sorted(legacy_tables - {t.name for t in db.metadata.sorted_tables})

        # Inicialización idempotente sobre los datos reales
        os.environ['SAMI_SQLITE_FK'] = '1'
        from app.services.bootstrap import initialize
        initialize(with_roadmap=True)
        from app.core.access import assign_profile
        from app.core.models import Profile, UserProfile
        from app.models.user import User
        for user in User.query.all():
            if not UserProfile.query.filter_by(user_id=user.id).first():
                profile = Profile.query.filter_by(key=user.role).first()
                if profile:
                    assign_profile(user, profile)
        db.session.commit()
        from app.blueprints.line_stops.membership import seed_members
        report['line_stop_members'] = seed_members()
        from app.services.schedule_service import sync_all_groups
        sync_all_groups()
        integrity = db.session.execute(db.text('PRAGMA integrity_check')).scalar()
        fk_problems = db.session.execute(db.text('PRAGMA foreign_key_check')).fetchall()
        report['integrity'] = integrity
        report['foreign_key_issues'] = len(fk_problems)
        if fk_problems:
            report['foreign_key_issues_sample'] = [tuple(r) for r in fk_problems[:10]]
    source.close()

    # Archivos
    copied_files = 0
    dest = os.path.join(out, 'uploads')
    for src in args.uploads:
        if not os.path.isdir(src):
            continue
        for base, _, files in os.walk(src):
            for name in files:
                full = os.path.join(base, name)
                target = os.path.join(dest, os.path.relpath(full, src))
                if os.path.exists(target):
                    continue
                os.makedirs(os.path.dirname(target), exist_ok=True)
                shutil.copy2(full, target)
                copied_files += 1
    report['files_copied'] = copied_files

    with app.test_request_context('/', base_url='http://localhost:5000'):
        # Reportes PDF de OT que ya no existen: se regeneran con los datos de la OT
        from app.models.attachment import Attachment
        from app.models.work_order_report import WorkOrderReport
        from app.services.pdf_generator import generate_work_order_pdf
        regenerated, regen_errors = 0, []
        for report_row in WorkOrderReport.query.all():
            rel = (report_row.file_path or '').replace('\\', '/')
            if rel.startswith('uploads/') and os.path.exists(os.path.join(dest, rel[len('uploads/'):])):
                continue
            order = report_row.work_order if hasattr(report_row, 'work_order') else None
            if order is None:
                from app.models.work_order import WorkOrder
                order = db.session.get(WorkOrder, report_row.work_order_id)
            try:
                info = generate_work_order_pdf(order)
                report_row.file_path, report_row.filename = info['file_path'], info['filename']
                report_row.file_size = info['file_size']
                db.session.commit()
                regenerated += 1
            except Exception as exc:
                db.session.rollback()
                regen_errors.append(f'{report_row.id}: {exc}'[:150])
        report['reports_regenerated'] = regenerated
        report['reports_regen_errors'] = regen_errors[:10]
        # Adjuntos subidos a mano que ya no existen: se conservan y se marcan
        lost = 0
        for att in Attachment.query.all():
            rel = (att.file_path or '').replace('\\', '/')
            if rel.startswith('uploads/') and not os.path.exists(os.path.join(dest, rel[len('uploads/'):])):
                note = '[archivo no disponible desde el sistema anterior]'
                if note not in (att.description or ''):
                    att.description = f"{note} {att.description or ''}".strip()[:200]
                lost += 1
        db.session.commit()
        report['attachments_lost_marked'] = lost

    with app.app_context():
        missing = []
        for model in (Attachment, WorkOrderReport):
            for item in model.query.all():
                rel = (item.file_path or '').replace('\\', '/')
                if rel.startswith('uploads/') and not os.path.exists(os.path.join(dest, rel[len('uploads/'):])):
                    missing.append(rel)
        report['referenced_files_missing'] = len(missing)
        report['referenced_files_missing_sample'] = missing[:10]

    def default(o):
        if isinstance(o, (datetime, date)):
            return o.isoformat()
        if isinstance(o, Decimal):
            return str(o)
        return str(o)
    with open(os.path.join(out, 'migracion_reporte.json'), 'w', encoding='utf-8') as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2, default=default)
    print(json.dumps({k: v for k, v in report.items() if k != 'copied'}, ensure_ascii=False, default=default))
    print('registros copiados:', sum(report['copied'].values()), 'en', len(report['copied']), 'tablas')


if __name__ == '__main__':
    main()
