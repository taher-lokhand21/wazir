# What powers it, and what it costs

Three options. They all run the same agent; the difference is whose computer does the thinking, what you pay, and which features work. Prices checked December 20, 2026.

| | Claude plan | OpenRouter | Ollama |
|---|---|---|---|
| Cost | $20 to $200 a month, flat | Pay per use | Free |
| Gmail and Drive | Yes | With [gmail-mcp](apps.md#several-google-accounts-or-no-claude-plan) | With [gmail-mcp](apps.md#several-google-accounts-or-no-claude-plan) |
| Google Calendar | Yes | No | No |
| Chrome | Yes | No | No |
| Web search | Yes | No, but it can open pages | No, but it can open pages |
| Asks for your OK | Before anything goes out | Same, plus more shell commands | Same, plus more shell commands |
| Where your data goes | Anthropic | OpenRouter and the model's host | Stays on your Mac |
| Computer needed | Any Mac with macOS 13+ | Same | 24 GB of memory or more |

**Pick a Claude plan unless you have a reason not to.** It's the only one with your calendar, Chrome and web search, and the easiest way to connect Gmail.

## Which Claude plan

| Plan | Price | What the kit uses | Good for |
|---|---|---|---|
| Free | $0 | Doesn't include Claude Code | |
| **Pro** | $20 a month, or $200 a year | Sonnet, with Haiku for quick questions | Start here |
| Max | $100 a month | Opus, with Haiku for quick questions | You text it all day, or also code with Claude |
| Ultra | $200 a month | Same as Max | You already have it |

Texting your agent uses the same allowance as the rest of your Claude use, with a five-hour limit and a weekly one ([Anthropic's explanation](https://support.claude.com/en/articles/11145838-using-claude-code-with-your-pro-or-max-plan)). Anthropic doesn't publish the limits as message counts, so the honest test is to run on Pro for a week and move up if you keep hitting them.

**Is this allowed on a plan?** Anthropic's [terms page](https://code.claude.com/docs/en/legal-and-compliance) says nothing in it stops you from signing in to the unmodified Claude Code program with your own subscription, which is what this does. Keep it to yourself: running other people's requests through your login isn't allowed.

## Why it's cheap to run

Every message carries instructions the model has to re-read. Standard Claude Code sends about 20,000 tokens of them. This kit sends about 6,400, by using a short prompt and nine tools.

Measured on one request that looks something up and then sends it, at pay-as-you-go prices:

| Model | Standard Claude Code | This kit |
|---|---|---|
| Opus 5.5 | $0.084 | $0.033 |
| Sonnet 5.5 | $0.043 | $0.016 |
| Haiku 5.5 | not measured | $0.001 |

On a plan you don't pay these amounts; they show how much further the same allowance goes. Long tasks and big documents cost more. The kit also starts a fresh conversation after two quiet hours, because long ones cost more per message.

To go further on Pro: use `fast:` for simple questions, and text `/new` when you change subject.

## OpenRouter

One account, hundreds of models, pay for what you use. Buying credit costs an extra 5.5%.

```bash
./kit brain openrouter
./kit key openrouter
./kit restart
```

Get a key at [openrouter.ai/keys](https://openrouter.ai/keys) and **set a spending limit on it**.

| Model | Per million tokens in / out |
|---|---|
| `anthropic/claude-haiku-5.5` (the kit's default) | $0.10 / $0.50 |
| `anthropic/claude-sonnet-5.5` | $2 / $10 |
| `qwen/qwen4-35b-a3b` | $0.02 / $0.15 |
| `openai/gpt-oss-120b` | $0.03 / $0.15 |

Change model with `./kit brain openrouter --model NAME`. OpenRouter [only guarantees](https://openrouter.ai/docs/guides/coding-agents/claude-code-integration) Claude Code with Anthropic's own models, and Anthropic doesn't support other models in it. They often work. Try `./kit demo` before relying on one.

**Privacy:** in [OpenRouter's settings](https://openrouter.ai/settings/privacy) you can require "zero data retention", so only hosts that don't store your prompts are used.

## Ollama

The model runs on your Mac and nothing is sent out. It's slower and makes more mistakes, and it needs a lot of memory.

1. Install [Ollama](https://ollama.com/download).
2. In its settings, set **Context length** to **64k**. The default on smaller Macs is 4k, too small for the agent's own instructions.
3. Run:

```bash
ollama pull gpt-oss:20b
./kit brain ollama
./kit demo
```

| Your Mac's memory | Try | Download |
|---|---|---|
| 8 or 16 GB | Use a Claude plan or OpenRouter | |
| 24 to 32 GB | `gpt-oss:20b` | 14 GB |
| 48 to 64 GB | `qwen4:35b-a3b` | 37 GB |
| 96 GB or more | `gpt-oss:120b` | 65 GB |

The memory column is our estimate: the model, plus room for the conversation, plus about 8 GB for macOS. We tested `gpt-oss:20b` on an M5 Pro with 64 GB, where it used 16 GB and answered a short question in about 17 seconds from cold. We haven't tested the others.

Ollama also sells cloud models. Those do send your messages out, so they aren't the private option.
