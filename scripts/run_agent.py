#!/usr/bin/env python3
"""Usage: run_agent.py <agent_id|all|due:<daily|weekly>>  Runs agents and prints JSON."""
import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core import agent, guard, store


def main():
    target = sys.argv[1] if len(sys.argv) > 1 else "all"
    _, agents = agent.profiles()
    if target == "all":
        ids = list(agents)
    elif target.startswith("due:"):
        ids = [i for i, a in agents.items() if a["schedule"] == target[4:]]
    else:
        ids = [target]
    if guard.kill_switch_on():
        print(json.dumps({"halted": "kill switch is on"}))
        return 0
    res = []
    # CEO last so it sees the others' work
    for i in sorted(ids, key=lambda x: x == "ceo"):
        try:
            res.append(agent.run_agent(i))
        except guard.Blocked as e:
            res.append({"agent": i, "blocked": str(e)})
        except Exception as e:
            store.log(i, "agent_crash", error=type(e).__name__)
            res.append({"agent": i, "crash": type(e).__name__})
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 1 if any("crash" in r for r in res) else 0


if __name__ == "__main__":
    sys.exit(main())
