"""Real read-only site tools used by agents. Standard library only."""
import re, time, urllib.request, urllib.error
import xml.etree.ElementTree as ET

UA = {"User-Agent": "ShamsAIOrg/1.0 (+site health check)"}


def fetch(url, timeout=20):
    t0 = time.time()
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read().decode("utf-8", "replace")
            return {"url": url, "status": r.status, "ms": int((time.time() - t0) * 1000),
                    "bytes": len(body), "body": body}
    except urllib.error.HTTPError as e:
        return {"url": url, "status": e.code, "ms": int((time.time() - t0) * 1000), "bytes": 0, "body": ""}
    except Exception as e:
        return {"url": url, "status": 0, "error": type(e).__name__, "ms": int((time.time() - t0) * 1000),
                "bytes": 0, "body": ""}


def sitemap_urls(base):
    """Follow sitemap-index.xml or sitemap.xml and return all <loc> URLs."""
    out, queue, seen = [], [base.rstrip("/") + "/sitemap-index.xml", base.rstrip("/") + "/sitemap.xml"], set()
    while queue:
        u = queue.pop(0)
        if u in seen:
            continue
        seen.add(u)
        r = fetch(u)
        if r["status"] != 200 or "<" not in r["body"][:200]:
            continue
        try:
            root = ET.fromstring(r["body"])
        except ET.ParseError:
            continue
        for loc in root.iter():
            if loc.tag.endswith("loc") and loc.text:
                (queue if loc.text.endswith(".xml") else out).append(loc.text.strip())
        if out:
            break
    return out


def page_facts(html):
    def first(p):
        m = re.search(p, html, re.S | re.I)
        return m.group(1).strip() if m else ""
    return {
        "title": first(r"<title[^>]*>(.*?)</title>"),
        "description": first(r'<meta[^>]+name=["\']description["\'][^>]+content=["\'](.*?)["\']'),
        "canonical": first(r'<link[^>]+rel=["\']canonical["\'][^>]+href=["\'](.*?)["\']'),
        "h1_count": len(re.findall(r"<h1[\s>]", html, re.I)),
        "has_jsonld": "application/ld+json" in html,
        "has_viewport": "name=\"viewport\"" in html or "name='viewport'" in html,
        "images_without_alt": len(re.findall(r"<img(?![^>]*\balt=)[^>]*>", html, re.I)),
        "forms": re.findall(r"<form[^>]*>", html, re.I)[:3],
        "placeholder_endpoints": re.findall(r"https?://[^\s\"']*REPLACE_ME[^\s\"']*", html),
        "internal_links": sorted(set(re.findall(r'href=["\'](/[^"\'#?]*)["\']', html)))[:200],
    }


def check_urls(urls, limit=40):
    """HEAD-style check using GET (sites often reject HEAD). Returns list of results without bodies."""
    res = []
    for u in urls[:limit]:
        r = fetch(u)
        res.append({k: r[k] for k in ("url", "status", "ms", "bytes")})
    return res
