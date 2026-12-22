# What powers it, and what it costs

Three options. They all run the same agent; the difference is whose computer does the thinking, what you pay, and which features work. Prices checked December 20, 2026.

| | Claude plan | OpenRouter | [Local](local.md) |
|---|---|---|---|
| Cost | $20 to $200 a month, flat | Pay per use | Free |
| Gmail and Drive | Yes | With [gmail-mcp](apps.md#several-google-accounts-or-no-claude-plan) | Gmail, with [gmail-mcp](apps.md#several-google-accounts-or-no-claude-plan) |
| Google Calendar | Yes | No | No |
| Chrome | Yes | No | No |
| Web search | Yes | No, but it can open pages | No, but it can open pages |
| Shell commands | In a sandbox | In a sandbox, asking more often | None |
| Asks for your OK | Before anything reaches other people, or is deleted or paid | Same | Same |
| Voice notes, reminders, memory, Sahifa | Yes | Yes | Yes |
| Where your data goes | Anthropic | OpenRouter and the model's host | Stays on your Mac |
| Speed and quality | Best | Depends on the model | From 32 GB, close to Claude on everyday requests and well behind on longer jobs; about half right below 24 GB ([our test](local.md#how-much-worse-is-it)) |
| Computer needed | Any Mac with macOS 13+ | Same | Apple silicon; 32 GB for good answers |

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

One account, hundreds of models, pay for what you use. Buying credit costs an extra 5.5%. **[Set it up step by step](openrouter.md)**: the account, credit, a key with a spending cap, and zero data retention.

| Model | Per million tokens in / out |
|---|---|
| `anthropic/claude-haiku-5.5` (the kit's default) | $0.10 / $0.50 |
| `anthropic/claude-sonnet-5.5` | $2 / $10 |
| `qwen/qwen4-35b-a3b` | $0.02 / $0.15 |
| `openai/gpt-oss-120b` | $0.03 / $0.15 |

Change model with `./kit brain openrouter --model NAME`. OpenRouter [only guarantees](https://openrouter.ai/docs/guides/coding-agents/claude-code-integration) Claude Code with Anthropic's own models, and Anthropic doesn't support other models in it. They often work. Try `./kit demo` before relying on one.

## Local

The model runs on your Mac with [OpenCode](https://opencode.ai) and [Ollama](https://ollama.com), and nothing you say to it leaves the Mac. It's free. From 32 GB of memory the best local models get everyday requests right nearly as often as Claude, more slowly, and fall well behind on longer jobs. Below 24 GB they get about half wrong and take minutes. [Everything about it](local.md), including how it did against Claude on the same real tasks.

```bash
./kit brain local
```
