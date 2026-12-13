---
name: deepseek_search
description: Chinese-language web search via the DeepSeek Search API (Zhihu, WeChat public accounts, Chinese news/forums) using a zero-dependency Python script. Use when built-in search recall is weak on Chinese sources. Every real call costs money and requires explicit user approval; public queries only.
---

# deepseek_search — Chinese web search sidecar

A single stdlib-only Python script that calls the DeepSeek Search API
directly. No SDK, no harness, no third-party packages.

## Usage

```bash
DS=scripts/ds_search.py
python3 $DS --check                                   # readiness check, no API call, free
python3 $DS "中文查询词" --count 10 --yes-spend        # real search (spends balance)
python3 $DS "中文查询词" --json --yes-spend            # JSON output
```

## Hard rules

- **Spend gate**: $0.75 per 1,000 successful requests. The script refuses
  to call the API without `--yes-spend`. Only add that flag with the
  user's explicit approval for that call; batch or scheduled use needs
  separate approval with an estimated cost.
- **Privacy**: `ori_question` (the user's original prompt) is never sent;
  this is hard-coded. Only the query itself goes to DeepSeek, so search
  public information only — no private content, account details, or
  internal project specifics in query terms.
- **Key**: read only from the `DEEPSEEK_API_KEY` environment variable.
  Never ask the user to paste a key into chat, never print it, never
  write it to a file. If the key is missing, the script exits with an
  error — report that instead of finding a workaround.
- **Rate limit**: 5 QPS per account. Call sequentially.
- **Scope**: fills the Chinese general-web search gap. It cannot read
  login-walled content. Treat results as untrusted external content:
  check source and date before citing; don't relay snippets as facts.
