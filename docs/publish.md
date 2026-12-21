# Let it put pages online

Text your agent *"make a page for Saturday's picnic with a map, and send me the link"*. It builds the page, asks you, and texts back an address like `picnic.yourname.workers.dev`.

It uses [Cloudflare](https://www.cloudflare.com), which hosts plain pages for free with [no limit on visits](https://developers.cloudflare.com/workers/static-assets/billing-and-limitations/).

## Set it up

1. Make a free account at [dash.cloudflare.com](https://dash.cloudflare.com). Open **Workers & Pages** once, which gives your account its web address.
2. Go to [API tokens](https://dash.cloudflare.com/profile/api-tokens), choose **Create Token**, then **Create Custom Token**. Give it these two permissions and nothing else:
   - Account, Workers Scripts, **Edit**
   - Account, Account Settings, **Read**
3. On the agent's Mac:

```bash
./kit key cloudflare
./kit restart
```

A box opens for the token. It goes into the Mac's Keychain. The agent can use it to publish and can't see it.

## Good for

Invitations, menus, a price list, a one-page site, a trip plan to share, a chart from a spreadsheet.

Ask for changes the same way: *"make the title bigger"*. Then *"take the picnic page down"* when it's over.

## What to know

- **Pages are public.** Anyone with the link can open them. The kit asks search engines not to list them. Leave out anything private.
- **You approve every time,** for new pages, changes and removals. What goes online is exactly what was there when it asked you.
- **It won't touch your other sites.** It can only replace or remove pages it made.
- **Plain pages only.** No forms that save answers, logins or databases.

For bigger things, use Claude Code on your main computer with [Cloudflare's own tools](https://developers.cloudflare.com/workers/get-started/guide/). An agent you text is good at small pages and poor at projects you need to look over as you go.
