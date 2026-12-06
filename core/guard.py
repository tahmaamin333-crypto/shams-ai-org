"""Kill switch and permission checks. Every agent action passes through here."""
import os
from . import store


class Blocked(Exception):
    pass


def cfg():
    return store.read_json(os.path.join(store.ROOT, "config", "guardrails.json"), {})


def kill_switch_on():
    c = cfg().get("kill_switch", {})
    if os.environ.get(c.get("env", "KILL_SWITCH"), "").lower() in ("1", "true", "on", "yes"):
        return True
    return os.path.exists(os.path.join(store.ROOT, c.get("file", "state/KILL_SWITCH")))


def check(agent_id, action):
    """Raise Blocked on kill switch or forbidden action. Return 'ok' or 'needs_approval'."""
    if kill_switch_on():
        store.log(agent_id, "blocked_kill_switch", action=action)
        raise Blocked("kill switch is on")
    c = cfg()
    if action in c.get("forbidden", []):
        store.log(agent_id, "blocked_forbidden", action=action)
        raise Blocked("forbidden action: " + action)
    if action in c.get("approval_required", []):
        return "needs_approval"
    return "ok"
