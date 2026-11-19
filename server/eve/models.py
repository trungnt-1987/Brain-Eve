"""Import every ORM model so that ``metadata`` is complete for Alembic and tests."""

from eve.auth.models import AuthSession, User
from eve.core.db import Base
from eve.security.models import AuditEvent, SecretRecord

metadata = Base.metadata

__all__ = ["AuditEvent", "AuthSession", "SecretRecord", "User", "metadata"]
