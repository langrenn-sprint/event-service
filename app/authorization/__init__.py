"""Authorization module initialization."""

from .authorization import (
    Role,
    RoleChecker,
    TokenError,
    TokenMissingError,
    TokenValidationError,
    document_roles,
    is_logged_in,
    require_roles,
)

__all__ = [
    "Role",
    "RoleChecker",
    "TokenError",
    "TokenMissingError",
    "TokenValidationError",
    "document_roles",
    "get_current_token",
    "is_logged_in",
    "require_roles",
]
