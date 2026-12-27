# Which apps to connect

This order isn't a guess. It comes from two months of logs on the setup this kit grew out of: which apps the agent reached for most, and which it hardly touched.

## The base set

| | Connect | Because you'll ask | How |
|---|---|---|---|
| **Day one** | Gmail | "Did the school reply?" It was the most used by a wide margin | `./kit connect` |
| **Day one** | Google Calendar | "What's on Thursday, and can you move the 3pm?" | `./kit connect` |
| **First week** | Chrome | Anything behind a login: flight check-in, bookings, orders | [Below](#chrome) |
| **First week** | Google Drive | "Find the lease and tell me the notice period" | `./kit connect` |

WhatsApp and the web are already built in. Those six cover most of what people text an assistant.

## Add these if they're part of your life

| If you | Connect | Because you'll ask |
|---|---|---|
| Have lots of calls | Your meeting notes app, such as Wispr Flow, Granola or Fireflies | "What did I promise Priya on Tuesday?" This was the biggest surprise in the logs: second only to email on the main computer |
| Work in a team chat | Slack or Microsoft Teams | "Anything I need to answer?" |
| Sell things | Your customer list, such as HubSpot or Attio | "When did we last talk to them?" |
| Run a business | Your books, such as QuickBooks or Xero | "Which invoices are late?" |
| Have an ITS number | [Al-Ishraaq](https://alishraaq.com) | "Send me the Das Surat bayaan." [How](#al-ishraaq) |
| Want to put pages online | Cloudflare | "Make an invite page and send me the link." [How](publish.md) |

**Go slowly.** Add one when you catch yourself wishing for it. Every app adds instructions the model has to read: with 19 connected, each message carried about 19,800 tokens before you'd said anything, against 6,400 with none. Each one is also something a trick email could try to use.

**Think twice about your bank.** If you connect one, choose a connection that can only look.

## Several Google accounts, or no Claude plan?

Use [gmail-mcp](https://github.com/taher-lokhand21/gmail-mcp). It takes longer to set up than Claude's own Gmail connection, and it does more:

- **Every account at once.** "Did anyone answer about the lease?" checks work and personal.
- **Works with OpenRouter and [the local model](local.md),** which can't use Claude's connections.
- **Edits Docs and Sheets,** and sends attachments.
- **Clear approvals.** The question on your phone shows who an email goes to and all of its text.

Make the Google key first: [step 1 of its instructions](https://github.com/taher-lokhand21/gmail-mcp#1-make-a-google-key), on any computer. Put the downloaded file on the agent's Mac, then:

```bash
./kit gmail --key ~/Downloads/client_secret_XXXX.json
./kit gmail --add you@gmail.com
./kit restart
```

`--add` opens Google's sign-in on the agent's screen. Repeat it for each account. The kit installs gmail-mcp, keeps the key in the Mac's Keychain, and points its downloads at the agent's work folder.

It covers Gmail and Drive. It doesn't do Google Calendar.

## Connecting them

`./kit connect` opens [claude.ai/customize/connectors](https://claude.ai/customize/connectors). Sign in to each app there; you can disconnect it there too. Two Google accounts? Add Gmail twice. Then:

```bash
./kit connect --check
```

These need a Claude plan. For apps that aren't on that page, see [Skills and tools](skills.md).

## Al-Ishraaq

[Al-Ishraaq](https://alishraaq.com) is a private library for mumineen: the Sahifa, bayaans, miqaats, reflections, ayat, hadith, kalaam, qasidas, a wiki and a Lisan al-Dawat dictionary. You can ask about any of it on the site, in your own words. Linking it lets you text the Sahifa questions to Wazir.

There's no account to make. You sign in with your ITS number, so each person links their own. On the agent's Mac:

```bash
./kit alishraaq
```

The site opens. Sign in if it asks, and press **Allow**. The key goes in the Mac's Keychain, where the AI can't see it. All it can do is look things up in the Sahifa, up to 60 times a day.

You get the Sahifa's own passages, the page they're printed on and a link to read the rest. No AI writes or shortens them: Wazir is only told which chapters were sent, and it's told never to give a ruling itself. For your own situation, ask your Aamil Saheb.

Al-Ishraaq gets your question and doesn't log it. To pick the passages it sends the question, without your name, to an AI host that doesn't keep it.

To unlink: `./kit alishraaq --off`, then **Disconnect** at [alishraaq.com/connect/wazir](https://alishraaq.com/connect/wazir).

## Chrome

1. On the agent's Mac, install Google Chrome and the [Claude extension](https://claude.com/chrome), and sign in to it with the same Claude account.
2. Sign in to the websites you want it to use. It never types passwords; it uses the sessions you leave open.
3. Run `./kit install --chrome`, then `./kit restart`.

Leave Chrome open. When a site wants a login or shows an "are you human" check, the agent sends you a screenshot and waits. You can clear it from your phone or main computer: [how](main-computer.md#see-its-screen).

**Be choosy.** Whatever Chrome is logged in to, the agent can see. Clicks in Chrome don't each ask for a "y"; Claude's own safety checks cover those, and the agent is told to stop before paying for anything. Keep your bank logged out.
