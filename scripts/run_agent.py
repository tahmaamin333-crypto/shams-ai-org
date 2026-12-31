#!/usr/bin/env python3
"""Usage: run_agent.py <agent_id|all|due:<daily|weekly>>  Runs agents and prints JSON.

The loop stops starting new agents once the time budget is used up, and each
agent is capped individually, so a slow run still finishes, commits state and
prints a summary instead of being killed by the job timeout.
"""
import sys, os, json, signal, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core import agent, guard, store

BUDGET = int(os.environ.get("AGENT_BUDGET_SECONDS", "1800"))   # whole loop: 30 min
PER_AGENT = int(os.environ.get("AGENT_MAX_SECONDS", "600"))    # one agent: 10 min
MIN_LEFT = int(os.environ.get("AGENT_MIN_LEFT_SECONDS", "60"))  # don't start with less than this


class AgentTimeout(Exception):
    pass


def _alarm(signum, frame):
    raise AgentTimeout()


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

    started = time.monotonic()
    res = []
    signal.signal(signal.SIGALRM, _alarm)
    # CEO last so it sees the others' work
    for i in sorted(ids, key=lambda x: x == "ceo"):
        left = BUDGET - (time.monotonic() - started)
        if left < MIN_LEFT:
            res.append({"agent": i, "skipped": "time budget"})
            print(f"[budget] skipping {i}: {int(left)}s left", file=sys.stderr)
            continue
        cap = int(min(PER_AGENT, left))
        try:
            signal.alarm(cap)
            res.append(agent.run_agent(i))
        except guard.Blocked as e:
            res.append({"agent": i, "blocked": str(e)})
        except AgentTimeout:
            store.log(i, "agent_timeout", seconds=cap)
            res.append({"agent": i, "timeout": cap})
            print(f"[budget] {i} timed out after {cap}s", file=sys.stderr)
        except Exception as e:
            store.log(i, "agent_crash", error=type(e).__name__)
            res.append({"agent": i, "crash": type(e).__name__})
        finally:
            signal.alarm(0)

    done = sum(1 for r in res if "crash" not in r and "timeout" not in r and "skipped" not in r and "blocked" not in r)
    bad = sum(1 for r in res if "crash" in r or "timeout" in r)
    skipped = sum(1 for r in res if "skipped" in r)
    print(f"[summary] done={done} failed={bad} skipped={skipped} elapsed={int(time.monotonic() - started)}s",
          file=sys.stderr)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
