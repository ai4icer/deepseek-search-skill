#!/usr/bin/env python3
"""DeepSeek Search API lightweight client (stdlib only).

Design constraints:
- Spend gate: a real call costs money ($0.75 / 1000 successful requests).
  Refuses to call the API unless --yes-spend is passed explicitly, so an
  AI agent cannot spend account balance by accident.
- Privacy: never sends ori_question (the user's original prompt).
  Only the search query itself leaves the machine. Public queries only.
- Key comes from the DEEPSEEK_API_KEY environment variable only,
  never from a CLI argument, never printed.
"""
import argparse
import json
import math
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

ENDPOINT = "https://api.deepseek.com/v1/tools/search"

# Hard cap on the API response body: a search reply is small JSON, so
# anything beyond this is a broken/hostile endpoint, not real results.
MAX_RESPONSE_BYTES = 2 * 1024 * 1024

# ANSI escape sequences and C0/C1 control characters (tab/newline are
# handled by whitespace collapsing in _clean_text). Search results are
# untrusted web content: passing escapes through would let a page
# repaint the terminal or inject fake lines into agent logs.
_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[@-Z\\-_]")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
# Unicode bidi overrides/isolates and zero-width/BOM marks: invisible in
# logs but can visually reorder a title/URL (Trojan-Source style spoofing).
_BIDI_RE = re.compile(r"[\u200b\u200e\u200f\u202a-\u202e\u2060\u2066-\u2069\ufeff]")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, "redirect refused", headers, fp)


def _clean_text(value):
    # Strip ANSI escapes / control characters first (untrusted web
    # content must not repaint terminals or forge log lines), then
    # collapse internal whitespace/newlines: a title containing a
    # newline would otherwise break the one-result-per-block output.
    if not isinstance(value, str):
        return ""
    return " ".join(_BIDI_RE.sub("", _CONTROL_RE.sub(
        "", _ANSI_RE.sub("", value))).split())


def _dedupe_key(url):
    """Canonical form for duplicate detection only (the original URL is
    kept in the output): scheme/host case, default ports, fragments and
    utm_* tracking parameters do not make a result a different page.
    Non-tracking query parameters are preserved, so ?page=1 vs ?page=2
    stay distinct."""
    parts = urllib.parse.urlsplit(url)
    host = (parts.hostname or "").lower()
    port = parts.port
    if port and not ((parts.scheme.lower() == "https" and port == 443)
                     or (parts.scheme.lower() == "http" and port == 80)):
        host = f"{host}:{port}"
    query = urllib.parse.urlencode([
        (k, v) for k, v in urllib.parse.parse_qsl(parts.query,
                                                  keep_blank_values=True)
        if not k.lower().startswith("utm_")])
    return urllib.parse.urlunsplit(
        (parts.scheme.lower(), host, parts.path.rstrip("/"), query, ""))


def parse_results(payload):
    """Normalize API results: http(s) URLs only, whitespace collapsed,
    duplicate URLs dropped, URLs containing ANSI/control/bidi
    characters rejected outright instead of being rewritten into a
    different link (canonical form: trailing slash, fragment,
    utm_* parameters, host case and default ports ignored), first hit
    wins. Non-string title/snippet/summary/date fields become ""/None
    instead of leaking odd types into agent pipelines."""
    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        raise ValueError("unexpected response shape: no results list")
    out, seen = [], set()
    for item in payload["results"]:
        if not isinstance(item, dict):
            continue
        raw_url = item.get("url")
        if isinstance(raw_url, str) and (_ANSI_RE.search(raw_url)
                                         or _CONTROL_RE.search(raw_url)
                                         or _BIDI_RE.search(raw_url)):
            continue  # invisible chars in a URL: reject, never rewrite the link
        url = _clean_text(raw_url)
        if not url.lower().startswith(("http://", "https://")):
            continue
        if any(ch.isspace() for ch in url):
            continue  # whitespace inside a URL: broken/hostile, not a link
        try:
            parts = urllib.parse.urlsplit(url)
            _ = parts.port  # raises ValueError on a malformed/out-of-range port
        except ValueError:
            continue  # one malformed result must not sink the whole batch
        if not parts.hostname or parts.username or parts.password:
            # Never pass through embedded credentials (user:pass@host):
            # they would leak into agent logs and downstream pipelines.
            continue
        key = _dedupe_key(url)
        if key in seen:
            continue
        seen.add(key)
        date = _clean_text(item.get("date"))
        out.append({
            "title": _clean_text(item.get("title")),
            "url": url,
            "snippet": _clean_text(item.get("snippet")),
            "summary": _clean_text(item.get("summary")),
            "date": date or None,
        })
    return out


def build_request_body(query, count):
    """Pure request-body builder (unit-testable, no network).

    ori_question is intentionally omitted: never send the user's prompt.
    Raises ValueError on an empty query or out-of-range count instead of
    silently clamping, so agent callers notice their own mistakes.
    """
    if not isinstance(query, str) or not query.strip():
        raise ValueError("query must be a non-empty string")
    if not isinstance(count, int) or isinstance(count, bool) or not 1 <= count <= 50:
        raise ValueError("count must be an integer in 1..50")
    return {"query": query.strip(), "count": count, "need_content": False}


def search(query, count, api_key, timeout=30):
    if not isinstance(api_key, str) or not api_key.strip() \
            or any(ch.isspace() or ord(ch) < 0x20 or ord(ch) == 0x7f
                   for ch in api_key):
        raise ValueError("api_key must be a non-empty string without whitespace/control characters")
    if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) \
            or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be a positive finite number")
    body = json.dumps(build_request_body(query, count)).encode("utf-8")
    req = urllib.request.Request(
        ENDPOINT,
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    opener = urllib.request.build_opener(NoRedirect)
    with opener.open(req, timeout=timeout) as resp:
        # Read one byte past the cap so an oversized body is detected
        # instead of silently truncated into invalid JSON.
        raw = resp.read(MAX_RESPONSE_BYTES + 1)
    if len(raw) > MAX_RESPONSE_BYTES:
        raise ValueError(
            f"response exceeds {MAX_RESPONSE_BYTES} bytes; refusing to parse")
    return parse_results(json.loads(raw.decode("utf-8")))


def main(argv=None):
    ap = argparse.ArgumentParser(description="DeepSeek Search API (Chinese web search sidecar)")
    ap.add_argument("query", nargs="?", help="search query (public information only)")
    ap.add_argument("--count", type=int, default=10, help="results 1-50 (default 10)")
    ap.add_argument("--json", action="store_true", help="output JSON instead of markdown")
    ap.add_argument("--check", action="store_true",
                    help="report readiness only; makes NO api call and spends nothing")
    ap.add_argument("--dry-run", action="store_true",
                    help="print the exact request body that would be sent; "
                         "no api call, no key needed, spends nothing")
    ap.add_argument("--yes-spend", action="store_true",
                    help="confirm this call may spend account balance ($0.75/1000 req)")
    ap.add_argument("--timeout", type=float, default=30,
                    help="network timeout in seconds, must be > 0 (default 30)")
    args = ap.parse_args(argv)
    if not 1 <= args.count <= 50:
        ap.error("--count must be in 1..50")
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        ap.error("--timeout must be a positive finite number")

    api_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()

    if args.check:
        print(f"endpoint: {ENDPOINT}")
        print(f"api_key_present: {bool(api_key)}")
        print("ori_question: never sent")
        print("cost: $0.75 per 1000 successful requests; real calls need --yes-spend")
        return 0

    if not args.query or not args.query.strip():
        ap.error("query is required unless --check")
    if args.dry_run:
        print(f"endpoint: {ENDPOINT}")
        print(json.dumps(build_request_body(args.query, args.count),
                         ensure_ascii=False, indent=2))
        print("dry-run: no api call made, nothing spent")
        return 0
    if not api_key:
        print("DEEPSEEK_API_KEY not set. Export it in the environment first.",
              file=sys.stderr)
        return 2
    if not args.yes_spend:
        print("Refusing to spend: pass --yes-spend to confirm this call may "
              "spend account balance ($0.75/1000 successful requests).",
              file=sys.stderr)
        return 3

    try:
        results = search(args.query, args.count, api_key, timeout=args.timeout)
    except urllib.error.HTTPError as e:
        print(f"HTTP {e.code} from DeepSeek Search API "
              f"(401=bad key, 402=no balance, 429=rate limit 5 QPS)", file=sys.stderr)
        return 4
    except Exception as e:  # network / parse errors: report, never fabricate
        print(f"search failed: {type(e).__name__}: {e}", file=sys.stderr)
        return 5

    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        for i, r in enumerate(results, 1):
            date = f" ({r['date']})" if r["date"] else ""
            print(f"{i}. {r['title']}{date}\n   {r['url']}\n   {r['snippet'] or r['summary']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
