"""File-based operational store: tasks, memory, logs, metrics. All JSON/JSONL, git-reviewable."""
import json, os, re, time, hashlib
ROOT = os.environ.get("SHAMS_ROOT", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STATE = os.path.join(ROOT, "state")


def _p(*a):
    p = os.path.join(STATE, *a)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    return p


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def log(agent, event, **kw):
    rec = {"ts": now(), "agent": agent, "event": event, **kw}
    with open(_p("logs", time.strftime("%Y-%m-%d") + ".jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def _norm_subject(s):
    s = (s or "").strip().lower()
    s = re.sub(r"[\u064b-\u0652]", "", s)
    s = re.sub(r"[^\w\u0600-\u06ff]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _tokens(s):
    return {w for w in _norm_subject(s).split() if len(w) > 2}


def _same_issue(a, b):
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return False
    return len(ta & tb) / min(len(ta), len(tb)) >= 0.6


def task_key(agent, kind, subject):
    return hashlib.sha1(f"{agent}|{kind}|{_norm_subject(subject)}".encode()).hexdigest()[:12]


def _tasks():
    return read_json(_p("tasks", "tasks.json"), [])


def _save_tasks(t):
    write_json(_p("tasks", "tasks.json"), t)


def create_task(to_agent, kind, subject, payload=None, from_agent="system", priority=3):
    """Create a task unless an open one with the same key exists (dedupe)."""
    tasks = _tasks()
    key = task_key(to_agent, kind, subject)
    for t in tasks:
        if t["status"] not in ("open", "running", "awaiting_approval"):
            continue
        if t["key"] == key and t["to"] == to_agent and t["kind"] == kind:
            return t, False
        if t["to"] == to_agent and t["kind"] == kind and _same_issue(subject, t["subject"]):
            return t, False
    t = {"id": "T-" + key + "-" + str(int(time.time())), "key": key, "to": to_agent, "from": from_agent,
         "kind": kind, "subject": subject, "payload": payload or {}, "priority": priority,
         "status": "open", "created": now(), "updated": now(), "result": None}
    tasks.append(t)
    _save_tasks(tasks)
    log(from_agent, "task_created", task=t["id"], to=to_agent, kind=kind)
    return t, True


def update_task(task_id, **kw):
    tasks = _tasks()
    for t in tasks:
        if t["id"] == task_id:
            t.update(kw)
            t["updated"] = now()
            _save_tasks(tasks)
            return t
    raise KeyError(task_id)


def open_tasks(agent=None):
    return sorted([t for t in _tasks() if t["status"] == "open" and (agent is None or t["to"] == agent)],
                  key=lambda t: (t["priority"], t["created"]))


def all_tasks():
    return _tasks()


def remember(agent, text, shared=False, tags=None):
    """Shared memory. Customer data must never be stored here."""
    path = _p("memory", "shared.json" if shared else f"{agent}.json")
    mem = read_json(path, [])
    mem.append({"ts": now(), "agent": agent, "text": text[:2000], "tags": tags or []})
    write_json(path, mem[-200:])


def recall(agent, limit=10, shared=True):
    mem = read_json(_p("memory", f"{agent}.json"), [])
    if shared:
        mem += read_json(_p("memory", "shared.json"), [])
    return sorted(mem, key=lambda m: m["ts"])[-limit:]


def bump_metric(name, n=1):
    path = _p("metrics", time.strftime("%Y-%m-%d") + ".json")
    m = read_json(path, {})
    m[name] = m.get(name, 0) + n
    write_json(path, m)


def metric(name, day=None):
    return read_json(_p("metrics", (day or time.strftime("%Y-%m-%d")) + ".json"), {}).get(name, 0)


def add_approval(agent, action, summary, ref=None):
    path = _p("approvals.json")
    a = read_json(path, [])
    item = {"id": "A-" + str(len(a) + 1), "ts": now(), "agent": agent, "action": action,
            "summary": summary, "ref": ref, "status": "pending"}
    a.append(item)
    write_json(path, a)
    log(agent, "approval_requested", approval=item["id"], action=action)
    return item
