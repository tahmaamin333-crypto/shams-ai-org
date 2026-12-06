"""Gemini-only model router: tier choice, retry with backoff, model fallback, budget cap.
Key comes from env GEMINI_API_KEY only. DeepSeek is intentionally not used (owner decision)."""
import os, json, time, urllib.request, urllib.error
from . import store


class LLMError(Exception):
    pass


API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


def _cfg():
    return store.read_json(os.path.join(store.ROOT, "config", "models.json"), {})


def pick_tier(task_kind="", complexity="normal", sensitive=False):
    if sensitive or complexity == "high" or task_kind in ("plan", "review", "write_article", "security_review"):
        return "smart"
    return "fast"


def _http(model, body, key, timeout):
    req = urllib.request.Request(API.format(model=model), data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "x-goog-api-key": key})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def generate(prompt, agent="system", tier="fast", system=None, json_mode=False, transport=None):
    """transport(model, body) -> response dict; used by tests. Real runs use HTTP."""
    c = _cfg()
    g = c["generation"]
    key = os.environ.get("GEMINI_API_KEY", "")
    if not key and transport is None:
        raise LLMError("GEMINI_API_KEY is not set")
    if store.metric("llm_calls") >= c["budget"]["daily_calls"]:
        raise LLMError("daily call budget reached")
    tiers = [tier] + ([t for t in ("fast", "smart") if t != tier] if c["fallback"]["cross_tier"] else [])
    models = [m for t in tiers for m in c["preferences"][t]]
    body = {"contents": [{"role": "user", "parts": [{"text": prompt[:24000]}]}],
            "generationConfig": {"temperature": g["temperature"], "maxOutputTokens": g["max_output_tokens"]}}
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    if json_mode:
        body["generationConfig"]["responseMimeType"] = "application/json"
    errors = []
    for model in models:
        for attempt in range(g["max_retries"]):
            t0 = time.time()
            try:
                resp = transport(model, body) if transport else _http(model, body, key, g["timeout_seconds"])
                text = "".join(p.get("text", "") for p in resp["candidates"][0]["content"]["parts"])
                if not text.strip():
                    raise LLMError("empty response")
                u = resp.get("usageMetadata", {})
                store.bump_metric("llm_calls")
                store.bump_metric("gemini_tokens", u.get("totalTokenCount", 0))
                store.log(agent, "llm_ok", model=model, ms=int((time.time() - t0) * 1000),
                          tokens=u.get("totalTokenCount", 0))
                return {"text": text, "model": model, "usage": u}
            except urllib.error.HTTPError as e:
                errors.append(f"{model}:HTTP{e.code}")
                if e.code in (400, 404):
                    break
                if e.code in (401, 403):
                    raise LLMError(f"auth failed ({e.code}); check GEMINI_API_KEY")
                time.sleep(0 if transport else g["backoff_seconds"] * (2 ** attempt))
            except Exception as e:
                errors.append(f"{model}:{type(e).__name__}")
                time.sleep(0 if transport else g["backoff_seconds"] * (2 ** attempt))
    store.log(agent, "llm_failed", errors=errors[-8:])
    raise LLMError("all models failed: " + ", ".join(errors[-8:]))
