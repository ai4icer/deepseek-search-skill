[English](README.md) | 简体中文

# deepseek-search-skill

一个零依赖的 [DeepSeek Search API](https://api-docs.deepseek.com/) 客户端和智能体技能（Agent Skill），用于中文网络搜索。仅需一个 Python 文件，只使用标准库，无需 `pip install`、SDK 或框架。

专为 AI 智能体打造。当智能体的内置搜索对中文信息源（知乎、微信公众号、中文新闻和论坛）的召回率较低时，该脚本可作为一个独立、可审计的辅助工具，直接访问 DeepSeek 的搜索端点。

## 为什么不使用完整的智能体运行框架？

集成搜索功能的智能体运行框架（Agent Harness）通常体积达数百 MB，还会在每次查询时一并发送额外的上下文信息（例如你的原始提示词）。本客户端只做一件事，即 `POST /v1/tools/search`，并内置了三项安全保护机制：

- **付费确认。** 实际调用会产生费用（每 1,000 次成功请求收费 $0.75）。除非显式传入 `--yes-spend`，否则脚本会拒绝调用 API，防止自主智能体意外消耗账户余额。
- **隐私保护。** 请求体仅包含 `query`、`count` 和 `need_content`。**绝不会发送** API 的可选字段 `ori_question`（你的原始提示词），这一点可直接通过源代码验证。只有搜索查询本身会离开本机，因此请仅将其用于搜索公开信息。
- **密钥安全。** API 密钥仅从 `DEEPSEEK_API_KEY` 环境变量中读取，绝不通过 CLI 参数传入，绝不打印，也绝不写入文件。脚本拒绝重定向，防止 `Authorization` 请求头被转发到其他主机。

## 环境要求

- Python 3.8+（仅使用标准库）
- 一个账户有余额的 DeepSeek API 密钥：<https://platform.deepseek.com/>

## 安装

```bash
git clone https://github.com/ai4icer/deepseek-search-skill.git
cd deepseek-search-skill
export DEEPSEEK_API_KEY="sk-..."   # 你自己的密钥，从 DeepSeek 平台获取
```

## 使用方法

```bash
# 就绪检查，不会调用 API，也不会产生任何费用
python3 scripts/ds_search.py --check

# 实际搜索（会消耗账户余额，因此需要显式传入确认参数）
python3 scripts/ds_search.py "全数字锁相环 ADPLL 综述" --count 10 --yes-spend

# 为智能体或流水线提供 JSON 格式的输出
python3 scripts/ds_search.py "中文大模型 开源 2026" --json --yes-spend
```

如果未传入 `--yes-spend`，脚本将以退出码 `3` 退出，不会产生任何费用。

退出码：`0` 成功，`2` 缺少 API 密钥，`3` 未确认付费，`4` HTTP 错误（401 密钥无效 / 402 余额不足 / 429 触发速率限制），`5` 网络或解析错误。

账户速率限制为 5 QPS，请按顺序调用，避免并发请求。

## 作为智能体技能使用

本仓库中的 `SKILL.md` 是一份开箱即用的技能定义文件，适用于支持 Markdown 技能的智能体运行时。将整个文件夹复制到你的技能目录中，智能体就能了解何时使用中文网络搜索，以及如何遵守付费确认机制和隐私规则。

## 环境变量

| 变量 | 是否必需 | 用途 |
|---|---|---|
| `DEEPSEEK_API_KEY` | 是（实际调用时） | 用于访问 `api.deepseek.com` 的 Bearer 密钥 |

## 费用说明

定价和免费额度政策由 DeepSeek 制定，可能随时调整。在按每 1,000 次请求 $0.75 的价格估算费用之前，请先在平台上核实。`--check` 始终免费，且完全离线运行。

## 许可证

MIT — 详见 [LICENSE](LICENSE)。