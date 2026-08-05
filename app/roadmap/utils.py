import json
from datetime import datetime
from app import db
from app.roadmap.models import RoadmapChangeLog
from flask_login import current_user

def log_change(task, action, changes=None):
    """Registra un cambio en el histórico."""
    log = RoadmapChangeLog(
        task_id=task.id,
        user_id=current_user.id,
        action=action,
        changes=json.dumps(changes) if changes else None
    )
    db.session.add(log)
    db.session.commit()

def get_task_diff(old_dict, new_dict):
    """Devuelve un dict con los campos que cambiaron (antes/después)."""
    diff = {}
    for key in old_dict.keys():
        if key in ['id', 'created_by', 'created_at', 'updated_at']:
            continue
        old_val = old_dict.get(key)
        new_val = new_dict.get(key)
        if old_val != new_val:
            diff[key] = {'old': old_val, 'new': new_val}
    return diff