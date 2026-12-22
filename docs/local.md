# Run it fully local

Wazir can run on a model that lives on your Mac. [Ollama](https://ollama.com) runs the model, and [OpenCode](https://opencode.ai), an open-source cousin of Claude Code, drives it. Nothing you text it goes to an AI company. It costs nothing beyond electricity.

**It will be slower and wrong more often.** A model small enough for a laptop is a different class of thing from Claude. We ran both on the same real tasks; [the results are below](#how-much-worse-is-it). Try it on a few things you would actually ask before you rely on it.

## Set it up

```bash
./kit brain local
```

That one command:

1. Installs Ollama and OpenCode with [Homebrew](https://brew.sh), if they're missing. Without Homebrew it tells you where to get them.
2. Picks the model that did best in our tests for your Mac's memory ([table below](#which-model-fits)) and downloads it: 4 GB, or 23 GB on a big Mac. Give it time.
3. Starts its own copy of Ollama in the background, with enough room for the agent's instructions. The Ollama app's default room, about 4,000 tokens, is too small, so the kit doesn't share it. Models you've already downloaded are reused.
4. Restarts Wazir on the new model.

To pick a model yourself: `./kit brain local --model NAME`, with any name from [Ollama's library](https://ollama.com/search?c=tools). To go back: `./kit brain claude`.

## Which model fits

| Your Mac's memory | Model the kit picks | Download | In our test |
|---|---|---|---|
| 8 to 31 GB | `qwen3.5:4b` | 4 GB | About half right, at 2½ minutes a request on an 8 GB M1 |
| 32 GB or more | `qwen3.6:35b` | 23 GB | Most requests right, at under a minute. It only wakes about 3B of itself per word, so it's quicker than its size |

Memory has to hold macOS, the model, and the conversation. A model that doesn't fit makes the Mac swap to disk, and everything crawls.

We tried a dozen models small enough for 8 GB ([below](#what-we-tried-on-an-8-gb-mac)) and nothing beat `qwen3.5:4b`. The 9B Qwen did worse on our requests than the 4B, so the kit doesn't pick it for 16 GB Macs. `qwen4:35b-a3b` (37 GB) is newer than the 35B the kit picks; we haven't tested it.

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
| Typical answer | 16 seconds in our test | About 2½ minutes on an 8 GB M1 |

Every tool request goes through the kit. OpenCode is set to ask about everything, and the kit answers each request with the same rules the Claude version uses: lookups go ahead, sends wait for your "y", the kit's own controls are refused. OpenCode is never told "always"; the kit keeps that list. File reads are checked too. A read that leads outside the agent's folder, through a shortcut (symlink) or otherwise, is refused. So is a read beside a file named AGENTS.md, because OpenCode would take that file as instructions.

## How much worse is it

A lot, on a small Mac. We took 14 requests from one owner's real week and ran them through both setups with the same tools: the owner's WhatsApp, their Gmail accounts, and web pages by address. Anything that would send or change something was refused, as a dry run. A separate grader scored each answer from 0 to 2 without knowing which setup wrote it, and checked disputed facts against the real inbox and chats.

| | Claude Opus, on a Claude plan | Qwen 3.5 4B, on an 8 GB M1 MacBook Air |
|---|---|---|
| Score | 24 of 28 | 4 of 28 |
| Fully right | 11 of 14 | None |
| No answer at all | None | 8 of 14, five of them stopped at the 7-minute limit |
| Typical time per request | 16 seconds | 4 minutes 38 seconds |
| All 14 | 6 minutes | 65 minutes |

| Kind of request | Claude Opus | Qwen 3.5 4B |
|---|---|---|
| Find something in email (4) | 8 of 8 | 3 of 8 |
| Find something in WhatsApp (2) | 2 of 4 | 0 of 4 |
| Text or email someone (3) | 6 of 6 | 0 of 6 |
| Plan something from web pages (2) | 2 of 4 | 0 of 4 |
| Write something, or give advice (2) | 4 of 4 | 1 of 4 |
| Search email across several steps (1) | 2 of 2 | 0 of 2 |

What went wrong for the small model:

- **It ran out of time.** Email searches fill its memory of the conversation fast; one request grew to 30,000 tokens. The M1 reads about 150 tokens a second, so every step re-reads for minutes.
- **It never tried to send.** On all three requests to text or email someone, it stopped before asking for a yes.
- **It made things up twice.** It said a meeting was declined when the email accepted it, and it said it had drafted an email after the draft was refused.

Both setups missed one WhatsApp question the same way: the person's newest messages were in a second chat under WhatsApp's newer "@lid" IDs. The instructions now tell both to look there.

This was the smallest model on the smallest Mac, and the Air was also running its owner's everyday agent, with 3 to 5 GB swapped to disk.

### What we tried on an 8 GB Mac

We then screened twelve setups on 8 of the same requests: lookups in email and WhatsApp, an inbox summary, a "when is my next flight", two sends, and a short letter. Claude Opus scored 16 of 16 on these. The same grader scored the rest against Opus's checked answers. Quality doesn't depend on the computer, so most were screened on a fast Mac and the finalists timed on the Air.

| Setup | Score | Median time on the 8 GB Air |
|---|---|---|
| `qwen3.6:35b` (needs 32 GB) | 13 of 16 | (doesn't fit) |
| `qwen3.5:4b`, results capped at 16 KB | 8 to 9 | 2 min 35 s |
| `qwen3.5:4b`, capped, thinking off | 3 to 8 | 1 min 38 s |
| `gemma4:e2b-it-qat` | 5 to 8 | 1 min 11 s |
| `lfm3` | 7 | |
| `ministral-3:3b` | 6 | |
| `qwen3.5:9b` (needs 16 GB) | 5 | |
| `bonsai-2` | 5 | |
| `qwen3.5:4b` as first tested, no cap | 3 | 3 min 23 s |
| `granite4:3b-h`, `granite4:7b-a1b-h`, `qwen3:4b-instruct` | 0 to 1 | |

Ranges are two runs of the same setup; small models vary that much from run to run.

- **The cap made the biggest difference.** One email search can return 100 KB, and a small model re-reads everything at every step. Wazir now cuts each tool result at 16 KB and tells the model it did.
- **Thinking off is faster and less reliable.** The kit leaves it on. To trade answers for speed, add `"local_reasoning": "none"` to `~/.wazir/config.json` and run `./kit restart`.
- **The fast models give up early.** Granite and Gemma answer in seconds on a fast Mac, after one search in one inbox, and then say nothing was found.
- **Writing and replying were the weak spot.** No small model wrote a usable letter, and none got the email reply fully right. They searched for the person instead of writing, or stopped before drafting.

On an 8 GB Mac, a Claude plan or OpenRouter is the way to get a capable assistant. Running fully local starts making sense at 32 GB.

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
