# Which apps to connect

Start with two. Add one more when you catch yourself wishing it could see something.

| | App | What you get | How |
|---|---|---|---|
| **Start with** | Gmail | "Did the school reply?" Drafts, and replies once you say yes | `./kit connect` |
| **Start with** | Google Calendar | "What's on Thursday?" Moving and creating events | `./kit connect` |
| Next | Google Drive | Finding and reading documents | `./kit connect` |
| Next | Chrome | Websites you're logged in to, like checking in for a flight | Below |
| If you use them | Slack, Notion and others | Same idea | `./kit connect` |

`./kit connect` opens [claude.ai/customize/connectors](https://claude.ai/customize/connectors). You sign in to each app there, and can disconnect it there. Two Google accounts? Add Gmail twice. Check what's connected with `./kit connect --check`.

These need a Claude plan. They don't work with OpenRouter or Ollama.

## Chrome

1. On the agent's Mac, install Google Chrome and the [Claude extension](https://claude.com/chrome), and sign in to it with the same Claude account.
2. Sign in to the websites you want it to use. It never types passwords; it uses the sessions you leave open.
3. Run `./kit install --chrome`, then `./kit restart`.

Leave Chrome open. When a site wants a login or shows an "are you human" check, the agent sends you a screenshot and waits.

**Be choosy.** Whatever Chrome is logged in to, the agent can see. Clicks in Chrome don't each ask for a "y"; Claude's own safety checks cover those, and the agent is told to stop before paying for anything. Keep your bank logged out.

## Other tools

If you have your own MCP servers, put them in `~/.whatsapp-agent/extra-mcp.json`, in the usual format, and run `./kit restart`:

```json
{ "mcpServers": { "notes": { "command": "/path/to/server", "args": [] } } }
```

They follow the same rule. A tool whose name says it only looks things up runs by itself. Everything else asks.
