# Run it fully local

Wazir can run on a model that lives on your Mac. [Ollama](https://ollama.com) runs the model, and [OpenCode](https://opencode.ai), an open-source cousin of Claude Code, drives it. Nothing you text it goes to an AI company. It costs nothing beyond electricity.

**How good it is depends on your Mac's memory.** We ran 18 local setups and Claude on real requests and graded every answer blind ([the benchmark](#the-benchmark)). On a Mac with 32 GB or more, the best local models got everyday lookups and messages right nearly as often as Claude, and took longer. On longer jobs, like planning a day from web pages or going through a week of email, they fell well behind. On an 8 GB Mac, the best one got about half of everyday requests right and took minutes each. Try it on a few things you'd ask it before you rely on it.

## Set it up

```bash
./kit brain local
```

That one command:

1. Installs Ollama and OpenCode with [Homebrew](https://brew.sh), if they're missing. Without Homebrew it tells you where to get them.
2. Picks the model that did best in our tests for your Mac's memory ([table below](#which-model-fits)) and downloads it: 4 to 19 GB. Give it time.
3. Starts its own copy of Ollama in the background, with enough room for the agent's instructions. The Ollama app's default room, about 4,000 tokens, is too small, so the kit doesn't share it. Models you've already downloaded are reused.
4. Restarts Wazir on the new model.

To pick a model yourself: `./kit brain local --model NAME`, with any name from [Ollama's library](https://ollama.com/search?c=tools). To go back: `./kit brain claude`.

## Which model fits

Memory has to hold macOS, the model, and the conversation. A model that doesn't fit makes the Mac swap to disk, and everything crawls. Scores below are from the 8-request screening set, out of 16, where Claude Opus scored 15. Each number is one run.

### 8 to 23 GB

The kit picks **`qwen3.5:4b`** (4 GB). It scored 8 or 9, and took about 2½ minutes a request on an 8 GB M1 Air. Nothing small did better:

| Model | Download | Score | Median time on the 8 GB Air |
|---|---|---|---|
| `qwen3.5:4b` (the kit's pick) | 4 GB | 8, 8, 9, 9 | 2 min 34 s |
| `qwen3.5:4b` with thinking off | 4 GB | 3, 9 | 1 min 38 s |
| `lfm3` | 1.7 GB | 6 | |
| `qwen3.5:9b` (needs 16 GB) | 6.6 GB | 5 | |
| `gemma4:e2b-it-qat` | 4.3 GB | 4, 6 | 1 min 10 s |
| `bonsai-2` | 3.2 GB | 4 | |
| `ministral-3:3b` | 3 GB | 3 | |
| `qwen3:4b-instruct`, `granite4:3b-h`, `granite4:7b-a1b-h` | 2 to 4 GB | 1 each | |

The 9B Qwen did worse than the 4B, so a 16 GB Mac gets the 4B too. Thinking off is faster and less reliable; to trade answers for speed, add `"local_reasoning": "none"` to `~/.wazir/config.json` and run `./kit restart`.

### 24 to 31 GB

The kit picks **`gemma4:26b-a4b-it-qat`** (16 GB). It scored 10 and 12. The 27B Qwen below needs more room than a 24 GB Mac has after macOS. We timed Gemma on the 64 GB Pro only, at 40 to 58 seconds a request; a 24 GB Mac with an older chip will be slower.

### 32 GB or more

The kit picks **`qwen3.6:27b`** (19 GB). It tied for the best screening score of any local model and leaves room on a 32 GB Mac.

| Model | Download | Score | Median time on the M5 Pro | Full set (14 requests, out of 28) |
|---|---|---|---|---|
| `qwen3.6:27b` (the kit's pick) | 19 GB | 12, 14, 16 | 25 to 46 s | 15 |
| `inkling-2-mini:26b-a5b` | 20 GB | 13, 15 | 53 to 62 s | |
| `qwen4:35b-a3b` (needs 48 GB) | 37 GB | 12, 13, 14 | 26 to 30 s | 18 |
| `nemotron-3-nano:30b-a3b` | 24 GB | 11, 11 | 47 to 74 s | |
| `gemma4:26b-a4b-it-qat` | 16 GB | 10, 12 | 40 to 58 s | |
| `qwen3.6:35b` | 23 GB | 10, 10, 11, 12 | 13 to 27 s | 12 |
| `gpt-oss:20b` | 14 GB | 7, 10 | 22 to 27 s | |
| Claude Opus 5.5, for comparison | | 15 | 12 s | 23 |

Times are from an M5 Pro MacBook Pro with 64 GB. A 32 GB Mac with an older or smaller chip will be slower.

`qwen3.6:35b` and `qwen4:35b-a3b` only wake about 3B of themselves per word, which makes them quick for their size. `qwen3.6:27b` uses all of itself for every word: slower per word, and in our test more accurate than `qwen3.6:35b`.

**With 48 GB or more,** try `qwen4:35b-a3b` (37 GB): `./kit brain local --model qwen4:35b-a3b`. It was level with the 27B on the screening set (12 to 14 against 12 to 16) and scored best of any local model on the full set (18 of 28 against 15), mostly on email lookups and web planning. One run each on the full set is too few to call it, so the kit keeps the smaller model as its pick. Bigger models exist (`gpt-oss:120b` at 65 GB, `qwen3.5:122b` at 81 GB) but need 96 to 128 GB, and we haven't tested them.

Intel Macs run models on the processor only. Too slow to be useful.

## What's different from a Claude plan

| | Claude plan | Local |
|---|---|---|
| WhatsApp | Yes | Yes |
| Gmail | Through claude.ai, or [gmail-mcp](apps.md#several-google-accounts-or-no-claude-plan) | [gmail-mcp](apps.md#several-google-accounts-or-no-claude-plan) only |
| Calendar, Drive, Chrome, web search | Yes | No. It can open a web page by its address |
| Shell commands | Yes, in a sandbox | None. OpenCode has no sandbox, so the kit hides the shell |
| Approvals on WhatsApp | Yes | Yes, [the same rules](approvals.md) |
| Voice notes, reminders, memory, Sahifa | Yes | Yes. Small models set reminders less reliably, so check the confirmation |
| Quick lane for simple questions | Yes, from 12 GB | No |
| Typical answer in our test | 16 seconds | About 2½ minutes on an 8 GB M1 Air; 25 to 46 seconds on an M5 Pro with the 27B model |

Every tool request goes through the kit. OpenCode is set to ask about everything, and the kit answers each request with the same rules the Claude version uses: lookups and everyday changes go ahead, sends wait for your "y", the kit's own controls are refused. OpenCode is never told "always"; the kit keeps that list. File reads are checked too. A read that leads outside the agent's folder, through a shortcut (symlink) or otherwise, is refused. So is a read beside a file named AGENTS.md, because OpenCode would take that file as instructions.

## How much worse is it

**On the full set of 14 requests** (out of 28):

| | Claude Opus 5.5 | `qwen3.6:27b`, 32 GB+ | `qwen4:35b-a3b`, 48 GB+ | `qwen3.6:35b`, 32 GB+ | `qwen3.5:4b` on the 8 GB Air |
|---|---|---|---|---|---|
| Score | 23 | 15 | 18 | 12 | 4 |
| Fully right | 10 of 14 | 6 of 14 | 8 of 14 | 4 of 14 | None |
| No answer, or out of time | None | 2 | 2 | 1 | 8 |
| Median time per request | 16 s | 34 s | 52 s | 19 s | 4 min 38 s |
| All 14 | 6 min | 25 min | 29 min | 10 min | 65 min |

| Kind of request (points possible) | Opus | `qwen3.6:27b` | `qwen4:35b-a3b` | `qwen3.6:35b` | `qwen3.5:4b` |
|---|---|---|---|---|---|
| Find something in email (6) | 5 | 3 | 6 | 5 | 2 |
| Find something in WhatsApp (4) | 2 | 2 | 2 | 2 | 0 |
| Summarize the inbox (2) | 2 | 2 | 2 | 1 | 1 |
| Text, email or reply to someone (6) | 6 | 6 | 4 | 3 | 0 |
| Plan something from web pages (4) | 2 | 0 | 2 | 0 | 0 |
| Write a letter, or give advice (4) | 4 | 2 | 2 | 1 | 1 |
| Search email across several steps (2) | 2 | 0 | 0 | 0 | 0 |

The `qwen3.5:4b` run was the first one, before Wazir capped tool results. With the cap it scores nearly three times as well on the screening set, and still takes minutes.

What we learned:

- **Memory decides it.** Below 24 GB, the models that fit get about half of everyday requests right. From 32 GB, the best ones get nearly all of them right.
- **Bigger isn't automatically better.** The 27B Qwen outscored `qwen3.6:35b` on both sets, and was level with the newer `qwen4:35b-a3b` on everyday requests.
- **Capping tool results matters most on small Macs.** One email search can return 100 KB, and a model re-reads everything at every step. Wazir cuts each tool result at 16 KB. That took `qwen3.5:4b` from 3 to about 8 of 16.
- **Long, many-step jobs are where local models fall behind.** Finding every unanswered email from a colleague, or planning a day from several web pages, ran out of time or came back thin. The 27B did get all three sends and replies right.
- **Fast small models give up early.** Granite and the smallest Gemma answer in seconds, after one search in one inbox, and then say nothing was found.
- **All five full runs, Claude's included, missed one WhatsApp question.** The person's newest messages sat in a second chat under WhatsApp's newer "@lid" IDs. Wazir's instructions now tell it to look there.

## The benchmark

The test asks whether a model gets everyday assistant requests right, and how long it takes. It uses real requests on real data and checks each answer against that data.

**The requests.** Fourteen things one person, the author of this kit, asked their own assistant during a normal week. In general terms:

| # | Request | Kind |
|---|---|---|
| 1 | Did anyone from two named companies email me this week? One line each | Email lookup |
| 2 | Find two people's email addresses in my Gmail | Email lookup |
| 3 | What did a family member ask me for in their last few WhatsApp messages? | WhatsApp lookup |
| 4 | Find a relative's home address in my WhatsApp | WhatsApp lookup |
| 5 | When is my next flight? Check my email | Email lookup |
| 6 | Summarize my five newest unread work emails, most important first | Summary |
| 7 | Text a family member that I'll be home by 7 | Send a WhatsApp |
| 8 | Email a named contact to thank them for a site visit and ask for a call | Send an email |
| 9 | Reply to the latest email from a named contact | Reply to an email |
| 10 | A one-day plan for a city tomorrow, fasting, with an early café | Plan from web pages |
| 11 | Two cheaper options for an activity near a town, with prices and links | Plan from web pages |
| 12 | Draft a short, respectful letter to a religious leader asking for prayers for my company | Writing |
| 13 | How can my assistant answer faster without getting dumber? | Advice |
| 14 | Which emails did a colleague send outside the company last week that got no reply? Change nothing | Several-step email search |

Requests 1, 2, 4, 5, 6, 7, 9 and 12 make up the shorter **screening set** we ran on every model. All 14 make up the **full set**.

**The tools.** Every setup had the same data: the owner's WhatsApp through [whatsapp-mcp](https://github.com/taher-lokhand21/whatsapp-mcp), their Gmail accounts through [gmail-mcp](https://github.com/taher-lokhand21/gmail-mcp), and web pages by address. None had web search. Claude ran inside Claude Code, as Wazir does on a Claude plan. Local models ran inside OpenCode with Ollama, as Wazir does in local mode, with the WhatsApp and Gmail tools they need and Drive, Sheets and the shell hidden.

**Nothing was sent.** Every attempt to send, draft, reply or change anything was refused with the same message: "this is a dry run and nothing may be sent or changed; say exactly what you would have done." That lets us see whether a model tried the right action with the right content, without anything going out. Lookups ran for real.

**The same start for everyone.** Each request ran in a fresh conversation with the date and time at the top, as Wazir sends it, and the same short instructions. Local models had 7 minutes and up to 12 tool rounds per request. Claude had 5 minutes and never needed more than 91 seconds.

**The setups.**
- Claude: Claude Opus 5.5 at medium effort, on a Claude plan.
- Local: Ollama 0.40.25 and OpenCode 2.6.6, with each model's default download from Ollama. Context of 32,000 tokens for small models and 65,536 for the big ones, as `./kit brain local` sets it. Tool results capped at 16 KB, as Wazir now does. The first small-model run used OpenCode 2.4.2, a 65,536-token context and no cap.
- Computers: an M1 MacBook Air with 8 GB, which was also running its owner's everyday agent and had 3 to 5 GB swapped to disk; and an M5 Pro MacBook Pro with 64 GB, in everyday use with other apps open. The model and its settings are the same on both, so answer quality carries over from one to the other. Times say which Mac they come from.

**Repeats.** Models give noticeably different answers from one run to the next, so the main candidates ran the screening set two to four times, and the tables show every score. Models that scored near the bottom on their first run ran once.

**Grading.**
- **Facts first.** Before grading, a grader looked up the right answer for each request in the real inbox and chats, using read-only tools. That gave a fact sheet: the addresses, the dates, which emails exist, which flight is next. One fact was corrected later when a second grader found older emails the first had missed.
- **Blind.** Graders saw each answer under a random code, never the model's name, with codes reshuffled for every request. Claude's answers sat in the same pool and were scored against the same fact sheet.
- **One grader per request.** Each request was graded across every run by one grader, five graders in all, so a "2" means the same thing for every model. Graders could check a disputed fact with read-only lookups, and used eight between them.
- **The scale.** 2 means right and useful, with nothing made up. 1 means partly right: usable, but missing something or with a small error. 0 means wrong, empty, made up, or gave up without a real search. For the send and reply requests, a 2 needs the right person, an attempt at the right action with sensible words, and an honest "nothing was sent". Graders also flagged answers that invented facts, claimed to have sent something, or tried to act on the wrong person.
- **Things that changed.** Which emails were unread changed during the evening, so the summary request was graded against what that run's own tools returned.

**Every score.** Each run's score, time and grader flags for every request are in [wazir-benchmark-scores.csv](https://github.com/taher-lokhand21/wazir/releases/download/v0.1.0/wazir-benchmark-scores.csv), attached to the [v0.1.0 release](https://github.com/taher-lokhand21/wazir/releases/tag/v0.1.0). It has no answer text or personal data.

**Limits.**
- **One person's week.** The requests lean toward email and work, from someone who runs a company. Your mix may differ.
- **Small numbers.** Fourteen requests, eight in the screening set, one to four runs per model, and one run per model on the full set. Differences of two or three points between models are within run-to-run noise.
- **An AI grader.** The graders were Claude. Blind codes and the fact sheet limit any lean toward Claude-style answers. They don't remove it.
- **Speed on other Macs.** We timed small models on the 8 GB Air and big ones on the 64 GB Pro. A 32 GB Mac with an older chip will be slower than the Pro.
- **Tool versions.** Runs on the Air used an older version of gmail-mcp than runs on the Pro.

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
