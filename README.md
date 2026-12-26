# deepseek-search-skill

A zero-dependency [DeepSeek Search API](https://api-docs.deepseek.com/) client and
agent skill for Chinese-language web search. One Python file, standard library
only — no `pip install`, no SDK, no framework.

Built for AI agents: when an agent's built-in search has weak recall on
Chinese-language sources (Zhihu, WeChat public accounts, Chinese news and
forums), this script gives it a direct, auditable sidecar to DeepSeek's
search endpoint.

## Why not a full harness?

Agent harnesses that bundle search tend to ship hundreds of megabytes and
send extra context (such as your original prompt) along with every query.
This client does exactly one thing — `POST /v1/tools/search` — with three
guardrails baked in:

- **Spend gate.** Real calls cost money ($0.75 per 1,000 successful
  requests). The script refuses to call the API unless `--yes-spend` is
  passed explicitly, so an autonomous agent cannot burn balance by accident.
- **Privacy.** The request body contains only `query`, `count`, and
  `need_content`. The API's optional `ori_question` field (your original
  prompt) is **never sent** — verified in the source, not just promised.
  Only the search query itself leaves the machine, so use it for public
  information only.
- **Key hygiene.** The API key is read from the `DEEPSEEK_API_KEY`
  environment variable only — never a CLI argument, never printed, never
  written to a file. Redirects are refused so the `Authorization` header
  cannot be bounced to another host.

## Requirements

- Python 3.8+ (standard library only)
- A DeepSeek API key with balance: <https://platform.deepseek.com/>

## Install

```bash
git clone https://github.com/ai4icer/deepseek-search-skill.git
cd deepseek-search-skill
export DEEPSEEK_API_KEY="sk-..."   # your own key, from the DeepSeek platform
```

## Usage

```bash
# Readiness check — makes NO api call and spends nothing
python3 scripts/ds_search.py --check

# Dry run — print the exact request body, no key needed, spends nothing
python3 scripts/ds_search.py "全数字锁相环 ADPLL 综述" --count 5 --dry-run

# Real search (spends balance, hence the explicit flag)
python3 scripts/ds_search.py "全数字锁相环 ADPLL 综述" --count 10 --yes-spend

# JSON output for agents / pipelines
python3 scripts/ds_search.py "中文大模型 开源 2026" --json --yes-spend
```

Without `--yes-spend` the script exits with code 3 and spends nothing.
Exit codes: `0` ok, `2` no API key, `3` spend not confirmed, `4` HTTP error
(401 bad key / 402 no balance / 429 rate limit), `5` network or parse error.

Account rate limit is 5 QPS — call sequentially, don't fan out.
Results are normalized before printing: non-http(s) URLs, URLs with
embedded credentials (`user:pass@host`), malformed-port URLs,
whitespace-containing URLs and
duplicate URLs are dropped (duplicates are detected on a canonical form that
ignores trailing slash, fragment, `utm_*` tracking parameters, host
case and default ports, while keeping real query parameters), and
text fields have ANSI/control and Unicode bidi-override characters
stripped and their whitespace collapsed to single spaces; a URL
containing such invisible characters is rejected outright rather than
rewritten into a different link.
`--count` must be 1–50 and `--timeout` a positive finite number;
invalid values fail fast (exit 2) instead of being silently clamped.

## Tests

Offline only — no network, no API key, no spend (spend gate, request-body
shape including the `ori_question` omission, and response parsing):

```bash
python3 -m unittest discover -s tests -v
```

## Use as an agent skill

`SKILL.md` in this repo is a drop-in skill definition for agent runtimes
that support Markdown skills: copy the folder into your skills directory
and the agent will know when to reach for Chinese web search, the spend
gate, and the privacy rules.

## Environment variables

| Variable | Required | Purpose |
|---|---|---|
| `DEEPSEEK_API_KEY` | yes (for real calls) | Bearer key for `api.deepseek.com` |

## Cost note

Pricing and free-credit policy are set by DeepSeek and may change; check
the platform before relying on the $0.75/1,000 figure. `--check` is always
free and offline.

## License

MIT — see [LICENSE](LICENSE).
