"""Generic agent runtime. Each agent: load profile, take open tasks, gather real evidence with tools,
ask Gemini for analysis, record result, hand off follow-up tasks, request approvals for gated actions."""
import json, os
from . import store, guard, llm, tools


def profiles():
    cfg = store.read_json(os.path.join(store.ROOT, "config", "agents.json"), {})
    return cfg.get("site", {}), {a["id"]: a for a in cfg.get("agents", [])}


# ---- evidence collectors: real checks, no model needed ----
def ev_site_health(site, n=12):
    base = site["live_url"]
    urls = tools.sitemap_urls(base)[:n] or [base + "/"]
    checks = tools.check_urls(urls, limit=n)
    bad = [c for c in checks if c["status"] != 200]
    slow = [c for c in checks if c["ms"] > 3000]
    return {"sitemap_total_checked": len(checks), "non_200": bad, "slow_over_3s": slow}


def ev_home_facts(site):
    r = tools.fetch(site["live_url"] + "/")
    f = tools.page_facts(r["body"]) if r["status"] == 200 else {}
    f.pop("internal_links", None)
    return {"status": r["status"], "ms": r["ms"], "bytes": r["bytes"], "facts": f}


def ev_links(site, n=25):
    r = tools.fetch(site["live_url"] + "/")
    links = tools.page_facts(r["body"])["internal_links"] if r["status"] == 200 else []
    return {"checked": tools.check_urls([site["live_url"] + l for l in links], limit=n)}


def ev_tasks(site):
    ts = store.all_tasks()
    counts = {}
    for t in ts:
        counts[t["status"]] = counts.get(t["status"], 0) + 1
    return {"task_counts": counts, "pending_approvals": [a for a in store.read_json(store._p("approvals.json"), []) if a["status"] == "pending"]}


EVIDENCE = {
    "ceo": [ev_tasks], "website_manager": [ev_site_health, ev_links], "content_manager": [ev_home_facts],
    "seo_manager": [ev_home_facts, ev_site_health], "marketing_manager": [ev_home_facts],
    "customer_service": [ev_home_facts], "solar_technical": [ev_home_facts],
    "database_manager": [ev_tasks], "security_engineer": [ev_home_facts],
    "performance_engineer": [ev_home_facts, ev_site_health], "analytics_manager": [ev_home_facts],
    "qa_engineer": [ev_home_facts, ev_links],
}

SYSTEM = ("You are {name} ({name_ar}) on the AI team that manages the solar company site Shams El Nile. "
          "Mission: {mission}\nGoals: {goals}\nRules: you cannot publish, spend, delete or change customer data. "
          "Base every finding only on the evidence given. If evidence is missing, say so. "
          "Reply as JSON: {{\"summary\": str, \"findings\": [str], \"severity\": \"ok|warn|critical\", "
          "\"handoffs\": [{{\"to\": agent_id, \"subject\": str, \"detail\": str}}], "
          "\"needs_approval\": [{{\"action\": str, \"summary\": str}}]}}. Allowed handoff targets: {targets}. ""Site scope and known facts: {site_notes} ""Never create a handoff for an issue that already has an open task with the same subject.")


def run_agent(agent_id, transport=None, max_tasks=3):
    site, agents = profiles()
    a = agents[agent_id]
    guard.check(agent_id, "run_agent")
    if not a.get("enabled", True):
        store.log(agent_id, "skipped_disabled")
        return {"agent": agent_id, "skipped": "disabled"}
    tasks = store.open_tasks(agent_id)[:max_tasks]
    if not tasks:
        tasks = [{"id": None, "kind": "routine", "subject": f"scheduled {a['schedule']} run", "payload": {}}]
    out = []
    for t in tasks:
        guard.check(agent_id, "run_task")
        if t["id"]:
            store.update_task(t["id"], status="running")
        evidence = {}
        for fn in EVIDENCE.get(agent_id, []):
            try:
                evidence[fn.__name__] = fn(site)
            except Exception as e:
                evidence[fn.__name__] = {"error": type(e).__name__}
        mem = [m["text"] for m in store.recall(agent_id, 5)]
        open_all = [{"to": x["to"], "subject": x["subject"]}
                    for x in store.all_tasks() if x["status"] == "open"][:30]
        prompt = json.dumps({"task": {k: t[k] for k in ("kind", "subject", "payload")}, "evidence": evidence,
                             "open_tasks_already_known": open_all,
                             "recent_memory": mem}, ensure_ascii=False)[:20000]
        system = SYSTEM.format(name=a["name"], name_ar=a["name_ar"], mission=a["mission"],
                               goals="; ".join(a["goals"]), targets=", ".join(a["handoff_to"]),
                               site_notes=site.get("notes", ""))
        try:
            r = llm.generate(prompt, agent=agent_id, tier=a["tier"], system=system, json_mode=True, transport=transport)
            res = json.loads(r["text"])
        except (llm.LLMError, json.JSONDecodeError) as e:
            store.log(agent_id, "task_failed", error=str(e)[:200])
            store.bump_metric("tasks_failed")
            if t["id"]:
                store.update_task(t["id"], status="failed", result={"error": str(e)[:200]})
            out.append({"task": t["id"], "failed": str(e)[:200]})
            continue
        made = 0
        for h in res.get("handoffs", [])[: guard.cfg()["limits"]["max_handoffs_per_run"]]:
            if h.get("to") in a["handoff_to"]:
                _, created = store.create_task(h["to"], "handoff", h.get("subject", "")[:120],
                                               {"detail": h.get("detail", "")[:1000], "evidence_from": agent_id},
                                               from_agent=agent_id)
                made += created
        approvals = []
        for n in res.get("needs_approval", []):
            if guard.check(agent_id, n.get("action", "")) == "needs_approval":
                approvals.append(store.add_approval(agent_id, n["action"], n.get("summary", "")[:500], t["id"])["id"])
        store.remember(agent_id, res.get("summary", "")[:500], tags=[res.get("severity", "ok")])
        store.bump_metric("tasks_done")
        final = {"summary": res.get("summary"), "severity": res.get("severity"), "findings": res.get("findings", [])[:10],
                 "model": r["model"], "handoffs_created": made, "approvals": approvals}
        if t["id"]:
            store.update_task(t["id"], status="awaiting_approval" if approvals else "done", result=final)
        store.log(agent_id, "task_done", task=t["id"], severity=res.get("severity"))
        out.append(final)
    return {"agent": agent_id, "results": out}
