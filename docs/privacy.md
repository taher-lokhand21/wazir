# Where your data goes

**Stays on your Mac,** in `~/.wazir`, readable only by your user:
- A copy of your WhatsApp messages from the day you link it, plus the history your phone hands over. This is a normal database file. Turn on FileVault if the Mac could be stolen.
- The WhatsApp session. Anyone who copies this file can act as you on WhatsApp, so don't back it up anywhere shared.
- Your notes, settings and logs, and what you and the agent said to each other, so it can look back.
- Your voice notes. They're turned into text on the Mac, and only the text goes further.

**Leaves your Mac** when you ask for something: your message, and whatever the agent reads to answer it.

| Set up with | Goes to |
|---|---|
| A Claude plan | Anthropic, under [its privacy policy](https://www.anthropic.com/legal/privacy). Check the training setting in your Claude account |
| OpenRouter | OpenRouter, then whichever company hosts the model. You can require hosts that don't store prompts |
| A model on your Mac ([local](local.md)) | Nowhere. Only what the tools themselves fetch, such as a web page |

Apps you link get what you ask of them. [Al-Ishraaq](apps.md#al-ishraaq), for one, gets your question and doesn't log it.

This project has no server and collects nothing.

Remember that your chats include other people's messages. If a conversation shouldn't go to an AI company, don't ask the agent about it.

## What protects you

- **Nothing goes to other people without a "y",** unless you said "always" for them or [wrote a rule](approvals.md). Deleting, paying, publishing and changing access ask too. The check sits outside the AI, in [policy.py](../agent/policy.py), so the AI can't talk itself past it. If the check breaks, the action is blocked.
- **You see everything you approve.** Who it goes to comes first, then the text. If a long text has to be cut, the question says so. A request too big to show is refused.
- **The file you approve is the file that's sent.** The kit sets a copy aside before it asks, so nothing can swap it afterwards.
- **Forwarded messages aren't orders.** When you pass on something another person wrote, Wazir treats it as reading material.
- **"Always" is narrow.** It covers one tool and the exact people in that request, or the exact file. It's never offered for deleting, paying, publishing, access or code.
- **You hear about every timer.** The kit itself tells you when a scheduled job is added, so a trick email can't slip one in quietly.
- **It only obeys your phone.** Orders typed on any other linked device are ignored, and you get a warning.
- **On [the local model](local.md) there is no shell at all,** and the kit checks every file it reads.
- **Its shell runs in a macOS sandbox.** Commands can only write inside the agent's work folder. They can't read your SSH keys, passwords, browser data or the kit's own secrets, and they can't touch its settings, approvals or the WhatsApp database. macOS enforces this, whatever the command says.
- **Changes made on the Mac reach your phone.** Allowing more needs a yes from you on WhatsApp. A new skill, tool or note is announced in your chat.
- **Skills lose their special powers.** A skill can ask to run programs or skip questions. The kit removes both when you add one.
- **Publishing goes through the kit.** The agent never sees your Cloudflare key, and it can't replace a site it didn't make.

## What doesn't

- **A clever trick could still leak something.** The agent can open web pages by itself, and a web address can carry a little information. On a Claude plan, Anthropic's safety check looks at each one. On the others, plain addresses open and anything with extra data in it waits for your "y". Neither is perfect.
- **It can read most other files on the Mac,** so it can find the PDF you asked for. On a shared or work Mac, give the agent its own macOS user.
- **Everyday changes don't ask.** A trick email could get it to add a calendar entry or make a document. If that worries you: `./kit approvals other ask`.
- **The kit goes by a tool's name.** A tool with a misleading name could be put in the wrong group. Run `./kit approvals "TOOL_NAME" ask` for any you're unsure of.
- **"Always" for a shared folder covers what goes in it later.** Anyone who can open that folder sees it. The same goes for a shared document or calendar.
- **Other programs you run can read what you can.** That includes the keys the kit keeps in the Mac's Keychain. The sandbox holds back Wazir, not an app you installed.
- **Extra tools aren't sandboxed.** A tool you add with `./kit tools` runs as a normal program on the Mac.
- **Chrome isn't sandboxed.** If you turn it on, the agent can do what a person at that browser could.
- **A "y" is a "y".** If you approve a bad message, it's sent.
- **WhatsApp can act on your account** for using an unofficial app.

To stop everything at once: on your phone, WhatsApp > Linked Devices > tap the Mac > Log out.

## What stays behind if you stop

`./kit uninstall --delete-data` deletes `~/.wazir` and Claude's own record of these conversations. These you remove yourself:

- The link on your phone: WhatsApp > Linked Devices.
- Apps you connected at [claude.ai](https://claude.ai/customize/connectors).
- gmail-mcp and its Google sign-in, if you used it. The command prints how.
- Al-Ishraaq, under **Disconnect** at [alishraaq.com/connect/wazir](https://alishraaq.com/connect/wazir).
