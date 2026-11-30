"""Transaction-scoped audit utility; callers commit catalog and audit together."""
import json
from fastapi.encoders import jsonable_encoder
from .models import AdminAudit


def log_action(db,user,action,entity,target_id,label,details=None):
    db.add(AdminAudit(actor_id=user.id,actor_name=user.username,action=action,entity=entity,
                      target_id=target_id,label=str(label)[:240],
                      details=json.dumps(jsonable_encoder(details or {}),ensure_ascii=False)))


def audit_out(row):
    return dict(id=row.id,actor_name=row.actor_name,action=row.action,entity=row.entity,
                target_id=row.target_id,label=row.label,details=json.loads(row.details),created_at=row.created_at)
