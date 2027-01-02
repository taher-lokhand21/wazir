# Wazir

Your own assistant, running on an old Mac at home, that you text on WhatsApp. A *wazir* was the king's trusted adviser: it handles things, and checks with you before anything important.

It answers in your own chat (commonly called "My notes (you)" or "Message yourself"), typed or by voice note. It can read your calendar, email and WhatsApp, search the web, work with files and do things on a timer. **Before it messages anyone, deletes, pays or publishes, it asks you, and nothing happens until you text back "y".**

![Two example chats: questions answered straight away, and a message to a friend that waits for a yes](docs/images/chat.png)

*An example conversation, drawn for this page.*

## What you need

- A Mac with macOS 13 or newer that can stay plugged in. An 8 GB MacBook Air is plenty. ([Which computers work](docs/hardware.md))
- A paid Claude plan. The $20 Pro plan is the right place to start. ([Plans, and cheaper or private options](docs/plans.md)) No plan? It can also run [entirely on the Mac](docs/local.md), free, slower and less capable.
- WhatsApp on your phone.
- Gmail and Google Calendar, if you want it to be useful on day one. ([Apps worth connecting](docs/apps.md))

> **Before you start:** WhatsApp's terms don't allow unofficial apps, and this uses one to link your account. WhatsApp [says](https://faq.whatsapp.com/1217634902127718) it can restrict or ban accounts for that. Decide if you're comfortable linking your number.

## What it's made of

| Piece | What it does | You get it |
|---|---|---|
| **Wazir** (this repo) | Reads your own WhatsApp chat, runs the assistant, asks before anything goes out | The setup below |
| **[whatsapp-mcp](https://github.com/taher-lokhand21/whatsapp-mcp)** | Links your WhatsApp to this Mac and lets the assistant read and send | Installed for you |
| **[gmail-mcp](https://github.com/taher-lokhand21/gmail-mcp)** | All your Gmail accounts, plus Drive, Docs and Sheets | Optional: `./kit gmail` ([when to use it](docs/apps.md#several-google-accounts-or-no-claude-plan)) |
| **Claude Code** | The brain, on your Claude plan or OpenRouter | Installed for you |
| **OpenCode and Ollama** | A brain that runs entirely on your Mac | Optional: [fully local](docs/local.md) |

## Set it up

### 1. Paste one line

On the Mac, press **⌘ Space**, type **Terminal**, press Return, and paste this:

```bash
curl -fsSL https://raw.githubusercontent.com/taher-lokhand21/wazir/main/start.sh | bash
```

It installs [Claude Code](https://claude.com/claude-code) if you don't have it, adds it to your shell's PATH, downloads this kit to `~/wazir`, and opens Claude there. [Read the script](start.sh) first if you like; it's short.

![Terminal with the start command](docs/images/start.png)

### 2. Get through Claude's first screens

The first time Claude Code opens on a Mac, it shows a few screens of its own before the setup starts:

1. **Text style.** Pick the one you find easiest to read and press Return.
2. **Sign in.** Choose your Claude account and sign in on the page that opens in your browser.
3. **Terminal setup.** Press Return. The changes it lists are fine, and you don't have to restart Terminal now.

![Claude Code's Terminal setup screen, ending with Press Enter to continue](docs/images/terminal.png)

If you use the Option key to type letters like é, or @ and [ on some keyboards, that stops working in Terminal. The screen says where to turn it back on.

4. **Trust this folder?** Here **"No" is already selected, so press the down arrow first**, then Return.

![Claude Code asking whether to trust the folder, with Yes selected](docs/images/trust.png)

If Claude Code was already on this Mac, you'll only see the last one.

Picked "No" by accident, or closed Claude? Press Return when Terminal offers to open it again. If you closed the window too, open a new one and paste `~/wazir/start.sh`. It carries on from there.

### 3. Let Claude do the setup

Claude checks your Mac, explains what it's about to do, and asks a few questions. Answer like you're texting someone.

![Claude Code checking the Mac and explaining the setup](docs/images/setup.png)

If a box offers to "teach auto mode about your environment", choose **Not now**.

### 4. Connect Gmail and Calendar

Claude opens [claude.ai/customize/connectors](https://claude.ai/customize/connectors). Click **Connect** next to Gmail and Google Calendar and sign in to Google. Tell Claude when you're done.

### 5. Scan the code

A page opens with a code on it.

![The pairing page with a QR code and three steps](docs/images/pair.png)

On your phone, open WhatsApp and go to Linked Devices:

![Drawing of the three steps on a phone: Settings then Linked Devices, Link a device, scan the code](docs/images/phone.png)

The page turns green when it works.

![The pairing page saying Linked](docs/images/linked.png)

### 6. Text yourself

Wazir says hello in your own chat, commonly called **My notes (you)** or **Message yourself**. If you can't see it, check **Archived** and **Locked Chats**. Reply to it. A 🤖 on your message means it's got it.

Last thing: Claude offers to keep the Mac awake with the lid shut. A password box opens on screen for that. Then put the Mac on a shelf, plugged in.

## Already use Claude Code, Codex or another agent?

Paste this into it, on the Mac that will run the agent:

```
Set up https://github.com/taher-lokhand21/wazir on this Mac for me.
Clone it to ~/wazir and follow AGENTS.md.
```

[AGENTS.md](AGENTS.md) gives it every step, what to ask you, and what to do when something breaks. Any agent can do the installing. The assistant itself runs on Claude Code, or on OpenCode when it runs [fully local](docs/local.md).

## The permissions, all in one place

**Your setup agent needs one:** running `./kit`, the script in this folder. Everything below happens through it.

| What | Why | Who says yes |
|---|---|---|
| Put files in `~/.wazir` | Settings, your WhatsApp session, logs. Only your user can read them | Covered by `./kit` |
| Download the WhatsApp bridge | [Open source](https://github.com/taher-lokhand21/whatsapp-mcp), checked against a fixed fingerprint | Covered by `./kit` |
| Download Whisper, 1.6 GB, in the background | To understand voice notes without sending them anywhere | Covered by `./kit` |
| Two background jobs | So it starts when you log in | Covered by `./kit` |
| Link WhatsApp | To read and send as you | You, by scanning the code |
| Gmail and Calendar | To look things up | You, at claude.ai |
| Mac password, once | To stay awake with the lid shut. Optional | You, in a macOS box |
| Cloudflare key | To put pages online. Optional | You, in a macOS box |
| [Other apps](docs/apps.md) | Only the ones you link. Optional | You, in each app |

It doesn't need Full Disk Access, Accessibility or screen recording.

**Once it's running,** lookups, drafts and everyday changes in your own apps just happen. Sending, sharing, deleting, paying, publishing and changing who has access wait for your "y". So does writing to a file, folder or calendar other people might see, until you say "always" for it. Answer "always" to stop it asking about one person, or [write your own rules](docs/approvals.md). Sharing a file with "anyone with the link" is always refused. Shell commands also run in a macOS sandbox that keeps them out of the rest of your Mac. ([What protects you, and what doesn't](docs/privacy.md#what-protects-you))

## Things to text it

- *what's on tomorrow, and is it going to rain?*
- *did the landlord ever reply about the boiler?*
- *find three dentists near home that take new patients, with prices*
- *move my 3pm to Thursday and tell everyone why*
- a photo of a flyer, with *add this to my calendar*
- a voice note, about any of these
- *every weekday at 7:30, tell me what's on today*
- *what was that dentist you found last month?*
- *remember that I don't take calls before 10*

Text **/help** for the short list of commands, **/stop** to stop it mid-task, **/schedules** to see what's on a timer, or **/new** to start over.

## Once it's working

- **[Voice notes, reminders and memory](docs/everyday.md).** What each one does and its limits.
- **[Choose what it asks you about](docs/approvals.md).** Stop it asking about your family, or never let it delete.
- **[Connect the right apps](docs/apps.md).** A base set of four, in the order they earn their keep.
- **[Reach it from your main computer](docs/main-computer.md).** Free with Tailscale. Your main Claude can then look after it for you.
- **[Give it your skills and tools](docs/skills.md).** Bring over what you already use in Claude Code.
- **[Let it put pages online](docs/publish.md).** Text it an idea, get back a link. Free with Cloudflare.
- **[Run it fully local](docs/local.md).** Nothing leaves your Mac. With 32 GB of memory, the best local models got everyday requests right nearly as often as Claude in our blind test, and fell well behind on longer jobs. On an 8 GB Mac the best one got about half right, at 2½ minutes each.

## If something's wrong

No 🤖 on your message within a few seconds means it's down. On the Mac:

```bash
cd ~/wazir && ./kit doctor
```

![The doctor command listing what works and how to fix what doesn't](docs/images/doctor.png)

Or run `claude` in that folder and say what you're seeing. It has the troubleshooting guide.

| Command | What it does |
|---|---|
| `./kit demo` | Try it in Terminal, without linking WhatsApp |
| `./kit doctor` | Find what's broken and how to fix it |
| `./kit restart` / `./kit stop` | Turn it on and off |
| `./kit skills` / `./kit tools` | See or change what it has been given |
| `./kit approvals` | See or change what it asks you about |
| `./kit gmail` | Add gmail-mcp for all your Gmail accounts |
| `./kit brain openrouter` | Switch to pay-per-use models on OpenRouter ([step by step](docs/openrouter.md)) |
| `./kit brain local` | Switch to a model on this Mac ([what that means](docs/local.md)) |
| `./kit update` | Get the newest version |
| `./kit uninstall` | Remove it |

## Good to know

- **What leaves your Mac:** whatever the agent reads for a task goes to the company running the model. [Where your data goes](docs/privacy.md)
- **It can be fooled.** An email or web page can contain text written to trick an AI. The "y" step is there for that, so read what you're approving.
- **It only takes orders from your phone.** Messages typed on WhatsApp Web or by another linked device are ignored.
- **After a restart** someone has to log in to the Mac before it comes back.

## Contributing

Issues and pull requests are welcome. This is a community project with no promised support. [AGENTS.md](AGENTS.md) has notes on the code, and `uv run pytest` runs the tests without needing an account or a phone.

Things that would help most: a Windows or Linux installer, reports from Intel Macs, and results from local models on bigger Macs.

## License

[MIT](LICENSE). The WhatsApp bridge it downloads is a separate program under [its own license](https://github.com/taher-lokhand21/whatsapp-mcp#license-and-credits). Not affiliated with WhatsApp, Meta or Anthropic.
