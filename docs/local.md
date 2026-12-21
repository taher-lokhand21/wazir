# Run it fully local

Wazir can run on a model that lives on your Mac. [Ollama](https://ollama.com) runs the model, and [OpenCode](https://opencode.ai), an open-source cousin of Claude Code, drives it. Nothing you text it goes to an AI company. It costs nothing beyond electricity.

**It will be slower and wrong more often.** A model small enough for a laptop is a different class of thing from Claude. We ran both on the same real tasks; [the results are below](#how-much-worse-is-it). Try it on a few things you would actually ask before you rely on it.

## Set it up

```bash
./kit brain local
```

That one command:

1. Installs Ollama and OpenCode with [Homebrew](https://brew.sh), if they're missing. Without Homebrew it tells you where to get them.
2. Picks the biggest model that fits your Mac's memory ([table below](#which-model-fits)) and downloads it. That's 3 to 37 GB, so give it time.
3. Starts its own copy of Ollama in the background, with enough room for the agent's instructions. The Ollama app's default room, about 4,000 tokens, is too small, so the kit doesn't share it. Models you've already downloaded are reused.
4. Restarts Wazir on the new model.

To pick a model yourself: `./kit brain local --model qwen3.5:9b`. To go back: `./kit brain claude`.

## Which model fits

| Your Mac's memory | Model the kit picks | Download | Notes |
|---|---|---|---|
| 8 GB | `qwen3.5:4b` | 3.3 GB | Works, slowly. Close other apps. This is the one we tested |
| 16 to 31 GB | `qwen3.5:9b` | 6.6 GB | The next size up. We haven't tested it with Wazir |
| 32 to 47 GB | `qwen3.6:35b` | 23 GB | Only wakes about 3B of itself per word, so it's quicker than its size |
| 48 GB or more | `qwen4:35b-a3b` | 37 GB | The newest Qwen, from December 2026 |

Memory has to hold macOS, the model, and the conversation. A model that doesn't fit makes the Mac swap to disk, and everything crawls.

`gpt-oss:20b` (14 GB) is also a reasonable choice from 24 GB. In our early tests it once said it had sent a message after being told no, so we default to Qwen.

Intel Macs run models on the processor only. Too slow to be useful.

## What's different from a Claude plan

| | Claude plan | Local |
|---|---|---|
| WhatsApp | Yes | Yes |
| Gmail | Through claude.ai, or [gmail-mcp](apps.md#several-google-accounts-or-no-claude-plan) | [gmail-mcp](apps.md#several-google-accounts-or-no-claude-plan) only |
| Calendar, Drive, Chrome, web search | Yes | No. It can open a web page by its address |
| Shell commands | Yes, in a sandbox | None. OpenCode has no sandbox, so the kit hides the shell |
| Approvals on WhatsApp | Yes | Yes, the same rules from [policy.py](../agent/policy.py) |
| Quick lane for simple questions | Yes, from 12 GB | No |
| Typical answer | 5 to 60 seconds | 1 to 5 minutes on an 8 GB M1 |

Every tool request goes through the kit. OpenCode is set to ask about everything, and the kit answers each request with the same rules the Claude version uses: lookups go ahead, sends wait for your "y", the kit's own controls are refused. OpenCode is never told "always"; the kit keeps that list. File reads are checked too. A read that leads outside the agent's folder, through a shortcut (symlink) or otherwise, is refused. So is a read beside a file named AGENTS.md, because OpenCode would take that file as instructions.

## How much worse is it

<!-- filled in from the eval -->

## Making it faster

- **Keep the conversation short.** Every message makes the model re-read the conversation so far. The kit starts a fresh one sooner on the local model; text **/new** to do it yourself.
- **Connect fewer tools.** Each tool's instructions are read with every message. The kit already hides the Drive, Docs and Sheets parts of gmail-mcp from the local model.
- **Give it the Mac to itself.** Quit other apps on the agent's Mac, especially browsers.

## Where things are

| What | Where |
|---|---|
| OpenCode's settings for Wazir | `~/.wazir/opencode/opencode.json`, rewritten at every start |
| OpenCode's log | `~/.wazir/logs/opencode.log` |
| The kit's Ollama log | `~/.wazir/logs/ollama.log` |
| Models | `~/.ollama/models`, shared with any other Ollama on the Mac |

The kit's Ollama listens on port 11435 and OpenCode on 4791, both only on this Mac. `./kit doctor` checks both.
