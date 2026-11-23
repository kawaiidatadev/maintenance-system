from flask import Blueprint

workflows_bp = Blueprint('workflows', __name__, url_prefix='/workflows')

from app.blueprints.workflows import models  # noqa: E402,F401  (tablas)
from app.blueprints.workflows import routes  # noqa: E402,F401


@workflows_bp.app_context_processor
def _workflow_helpers():
    """Helpers para el panel de flujo en OT / servicio externo (parcial workflows/_doc_panel.html)."""
    from app.blueprints.workflows import engine

    def workflow_panel(doc_type, obj):
        from flask_login import current_user
        if obj is None:
            return None
        inst = engine.latest_instance(doc_type, obj.id)
        return {
            'instance': inst,
            'badges': engine.status_badges(doc_type, obj),
            'can_act': bool(inst and engine.is_approver(inst, current_user)),
            'can_restart': bool(inst and inst.state == 'rejected'),
        }

    return {'workflow_panel': workflow_panel, 'workflow_status_badges': engine.status_badges}
