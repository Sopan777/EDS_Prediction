"""
services/audit/identity.py
==========================
Who performed an action, for audit records.

Under the Bosch SSO profile the actor is the signed-in user: a stable id derived from the
identity provider's issuer and subject, plus the display name the provider asserted. Names
or roles sent by the browser are never used for audit records in that profile. Without SSO
(local development) the previous behaviour stays: the name the page supplied, marked as
unverified.

``ActorContextMiddleware`` makes the actor of the current request available to code that
has no request object (``services.audit.logger.log_event``, the prediction services).
"""
from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass
from typing import Optional

ROLE_SESSION_KEY = "bosch_oidc_roles"
NAME_SESSION_KEY = "bosch_display_name"


@dataclass(frozen=True)
class Actor:
    id: str            # stable id (Bosch: "bosch-<sha256(issuer, subject)>")
    name: str          # display name for people reading the audit trail
    role: str          # highest application role(s), e.g. "EDAX.CRI.RuleAdmin"
    verified: bool     # True when the identity comes from the SSO session


_current: ContextVar[Optional[Actor]] = ContextVar("edax_actor", default=None)


def _roles_label(roles) -> str:
    return ", ".join(sorted(roles)) if roles else ""


def actor_from_request(request, fallback_name: str = "Lab Metallurgist") -> Actor:
    user = getattr(request, "user", None)
    session = getattr(request, "session", None)
    roles = session.get(ROLE_SESSION_KEY) if session is not None else None
    if user is not None and getattr(user, "is_authenticated", False):
        name = (session.get(NAME_SESSION_KEY) if session is not None else None) or user.get_username()
        return Actor(id=user.get_username(), name=str(name)[:128], role=_roles_label(roles)[:64],
                     verified=bool(roles))
    supplied = request.headers.get("X-Analyst-Name", "") if hasattr(request, "headers") else ""
    return Actor(id="unverified", name=(supplied or fallback_name)[:128], role="", verified=False)


def current_actor() -> Optional[Actor]:
    return _current.get()


def verified_name(request, supplied: Optional[str], default: str) -> str:
    """Name for a stored record: the SSO actor when signed in, else what the page supplied."""
    actor = actor_from_request(request, fallback_name=default)
    if actor.verified:
        return actor.name
    return (supplied or default)[:128]


class ActorContextMiddleware:
    """Expose the request's actor to service code for the duration of the request."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        token = _current.set(actor_from_request(request))
        try:
            return self.get_response(request)
        finally:
            _current.reset(token)
