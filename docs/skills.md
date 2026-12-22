# Skills and tools

**A skill** is a folder of instructions for one kind of job: how you like reports laid out, how you write to customers, how to plan a trip. **A tool** connects an app that isn't on Claude's connectors page.

If you already use Claude Code on another computer, you've probably collected both. Here's how to give them to your agent.

## Skills

Add one from a folder:

```bash
./kit skills add ~/.claude/skills/trip-planner
./kit restart
```

Or from GitHub. Leave the name off to see what's in a collection:

```bash
./kit skills add https://github.com/anthropics/skills frontend-design
```

`./kit skills` lists what it has, and `./kit skills remove NAME` takes one away.

**Which ones?** Two are worth having early:

- **How you write.** Make it yourself. It improves every email and message the agent drafts.
- **frontend-design,** from the collection above, if you'll [publish pages](publish.md).

Skills for Word, Excel and PDF files are popular too. They need extra programs on the Mac, so ask your main Claude to set those up. Skip skills made for programming; your agent will rarely need them.

Here's a "how you write" skill to start from. Save it as `my-voice/SKILL.md`, then run `./kit skills add my-voice`:

```markdown
---
name: my-voice
description: How I write. Use before drafting any message, email or post for me.
---
- Short sentences. No exclamation marks.
- Start with the point. Say what I need and by when.
- Sign off "Thanks, Sam" for work and just "S" for friends.
- Never say "I hope this email finds you well".
```

**Only add skills you trust.** Your agent follows them. The kit limits the damage a bad one can do: it drops any request to run programs or skip questions, and sending still needs your "y". It can't judge the instructions themselves, so read them first.

## From your main computer

Once you've [connected the two](main-computer.md), ask Claude Code on your main Mac:

```
Copy my skills trip-planner and my-voice to my agent (ssh agent-mac).
Follow "From the owner's main computer" in ~/wazir/AGENTS.md there.
```

Resist copying everything. A handful the agent uses beats thirty it has to read past.

## Tools

On the agent's Mac, add the tool to Claude Code the usual way and check that it works there. Then hand it to the agent:

```bash
claude mcp add --scope user notes -- /path/to/notes-server
./kit tools import notes
./kit restart
```

`./kit tools import` on its own lists what's available. The [same rules](approvals.md) apply: lookups and everyday changes run by themselves, and anything that sends, deletes, pays, publishes or changes access asks you. The kit goes by the tool's name, so for one you're unsure of, run `./kit approvals "TOOL_NAME" ask`.

Tools run as ordinary programs with your account's access, outside the agent's sandbox. Add ones from people you trust.
