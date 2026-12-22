"""
core/services.py
----------------
Shared service functions for the core app.

get_config()   – reads a SystemConfiguration value from the DB (always fresh).
audit_write()  – inserts an append-only AuditLog record.
"""
from __future__ import annotations

from typing import Any, Callable


def get_config(key: str, cast: Callable = str) -> Any:
    """
    Read a SystemConfiguration value by key and return it cast to `cast`.

    Args:
        key:  The SystemConfiguration.key to look up.
        cast: A callable to convert the stored string value (e.g. Decimal, bool).
              Defaults to str (no conversion).

    Returns:
        The value after applying `cast`.

    Raises:
        SystemConfiguration.DoesNotExist: if no record with the given key exists.
    """
    # Import inside function to avoid circular imports at module load time.
    from core.models import SystemConfiguration
    obj = SystemConfiguration.objects.get(key=key)
    return cast(obj.value)


def audit_write(
    user,
    action: str,
    model_name: str,
    object_id: str,
    old_value,
    new_value,
    ip_address: str | None = None,
) -> None:
    """
    Insert a new AuditLog record.

    This function must never be called on an existing AuditLog record.
    It is safe to call from post_save signal handlers.

    Args:
        user:        The User who performed the action (may be None for system events).
        action:      Short action label, e.g. 'USER_CREATED', 'ROLE_CHANGED'.
        model_name:  Name of the affected model, e.g. 'User', 'Member'.
        object_id:   String PK of the affected object.
        old_value:   Dict or None — previous state snapshot (stored as JSON).
        new_value:   Dict or None — new state snapshot (stored as JSON).
        ip_address:  IPv4 or IPv6 address of the requesting client, or None.
    """
    from core.models import AuditLog
    AuditLog.objects.create(
        user=user,
        action=action,
        model_name=model_name,
        object_id=str(object_id),
        old_value=old_value,
        new_value=new_value,
        ip_address=ip_address,
    )
