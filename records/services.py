from announcements.services import sanitize_internal_link

from .models import ActivityLog


def record_activity(
    actor,
    *,
    module,
    action,
    target_reference,
    summary,
    target_url="",
    previous_state="",
    new_state="",
):
    clean_ref = " ".join((target_reference or "").replace("\x00", "").split())[:120]
    clean_summary = " ".join((summary or "").replace("\x00", "").split())[:500]
    if not clean_ref or not clean_summary:
        return None

    actor_obj = actor if getattr(actor, "is_authenticated", False) else None
    if actor_obj is not None:
        actor_name = (actor_obj.get_full_name() or actor_obj.username or actor_obj.email)[:120]
        actor_role = actor_obj.role_label[:20]
    elif actor is not None and getattr(actor, "pk", None):
        actor_obj = actor
        actor_name = (actor.get_full_name() or actor.username or actor.email)[:120]
        actor_role = actor.role_label[:20]
    else:
        actor_name = "System"
        actor_role = "System"

    return ActivityLog.objects.create(
        actor=actor_obj,
        actor_name=actor_name,
        actor_role=actor_role,
        module=module,
        action=action,
        target_reference=clean_ref,
        target_url=sanitize_internal_link(target_url),
        summary=clean_summary,
        previous_state=(previous_state or "").replace("\x00", "").strip()[:64],
        new_state=(new_state or "").replace("\x00", "").strip()[:64],
    )
