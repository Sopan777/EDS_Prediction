"""
services/audit/logger.py
========================
System audit log helper for Dhatu Bodh EDAX.
"""

import json
import time
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from apps.history.models import AuditLog


def log_event(
    user_name: str = "Lab Operator",
    user_role: str = "Metallurgist",
    action: str = "General System Event",
    action_type: str = "Calibration",
    entity_id: Optional[str] = None,
    details: Optional[Dict[str, Any]] = None,
    impact_type: str = "neutral",
    user_id: str = "usr-current",
) -> str:
    """Record an audit trail event directly into SQLite via Django ORM.

    When the request comes from an SSO session, the actor of the session replaces the
    user name, role and id passed by the caller (callers pass names taken from the page)."""
    from services.audit.identity import current_actor

    actor = current_actor()
    if actor is not None and actor.verified:
        user_name, user_role, user_id = actor.name, actor.role or user_role, actor.id[:64]
    log_id = f"audit-{uuid.uuid4().hex[:16]}"
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    AuditLog.objects.create(
        id=log_id,
        timestamp=now_str,
        user_id=user_id,
        user_name=user_name,
        user_role=user_role,
        action=action,
        action_type=action_type,
        entity_id=entity_id or "All",
        details_json=json.dumps(details or {}),
        impact_type=impact_type,
    )

    try:
        from services.audit.terminal_logger import get_terminal_logger
        tlog = get_terminal_logger("dhatu_bodh.audit")
        tlog.debug(
            f"Audit [{action_type}] ({entity_id or 'All'}): {action} by {user_name} ({user_role})"
        )
    except Exception:
        pass

    return log_id


def get_audit_logs(
    action_type: Optional[str] = None,
    limit: int = 200,
) -> List[Dict[str, Any]]:
    qs = AuditLog.objects.all()
    if action_type and action_type != "All":
        qs = qs.filter(action_type=action_type)
    logs = qs[:limit]
    return [log.to_frontend_dict() for log in logs]
