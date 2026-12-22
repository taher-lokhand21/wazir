# What it asks you about

Wazir gets on with things. It stops and asks on WhatsApp when a mistake would reach someone else or be hard to undo.

| Kind of action | Out of the box | Examples |
|---|---|---|
| `lookups` | Just does it | Read email, search a chat, check a calendar |
| `other` | Just does it | Add an event, save a draft, label an email, make a new document |
| `sends` | Asks | Message someone, reply, invite, share a file with a person, move an event (it may have guests), change a file or calendar that other people may be able to open |
| `deletes` | Asks | Delete an email, cancel a booking |
| `money` | Asks | Pay, order, book |
| `public` | Asks | Put a page online |
| `access` | Asks | Change a password, a permission, a forwarding rule |
| `code` | Asks | Run a script inside a connected app |

A question looks like this. You see everything the action contains.

```
Can I do this? send message (whatsapp)
recipient: Yusuf
message: Running 10 minutes late, start without me

Reply y A7 or n A7 (you can add a reason), or always A7 to stop asking when it goes to Yusuf.
```

- **`y A7`** does it this once.
- **`n A7 too formal`** doesn't, and tells it why.
- **`always A7`** does it, and stops asking about *that tool to those exact people*. A message to Yusuf and Zahra together still asks. So does an email to Yusuf, and so does a message with a file in it.

You can leave the code out and text just `y`, right after the question or as a reply to it. If Wazir has written something else since, it checks which one you mean. A plain `n` works any time.

**Files, folders and calendars.** Wazir can't tell who else can open the budget sheet you name, so it asks before it writes there. Answer `always` and it won't ask about that one again. Documents it made itself, and your main calendar, don't ask.

"Always" is offered for sends when the request itself says who it goes to. Deletes, money, public pages, access and code come up every time, unless you write a rule yourself.

Text **/approvals** to see your "always" answers, **/approvals off 2** to take one back, or **/approvals off** to take back all of them.

## Your own rules

On the Mac:

```bash
./kit approvals                                      # what happens now
./kit approvals sends allow                          # never ask about sends
./kit approvals "send_message(recipient=1408555*)" allow
./kit approvals "send_draft" ask                     # and never offer "always" for it
./kit approvals "*delete*" deny                      # not even with a yes
./kit approvals sends --off                          # back to asking
./kit restart
```

A rule is a kind of action from the table, or the name of a tool. `*` stands for anything. `tool(field=value)` looks inside the request, so `create_event(attendees=*@family.example)` covers events where every guest has that ending.

Each rule ends in one word:

- **allow**: just do it.
- **ask**: ask every time.
- **deny**: never, and don't ask.

When several of your rules fit, the strictest one wins. Your rules beat the "always" answers, and those beat the table. An `allow` with a person in it has to be true of everyone the action reaches, so one more person and it asks. It never covers a file; to send files without being asked, allow the tool itself, as in `"send_file"`. An `ask` or `deny` with a person in it applies as soon as that person is anywhere on the list.

**Allowing more takes a yes from your phone.** When a command on the Mac would let something through that used to ask, Wazir texts you first and changes nothing until you answer. Making it stricter happens straight away.

They're saved in `~/.wazir/config.json` under `approvals`. A rule with a typo is refused, so it can't loosen anything by accident.

**Before you allow all sends:** the question is also what stops a trick email from making Wazir write to people as you. Allow the people you trust, one at a time, and that protection stays for everyone else.

## What no rule changes

- Sharing with "anyone who has the link" is refused.
- A database "query" counts as a lookup only when it's one plain read. Anything else counts as `code`.
- Opening a web address through a connected app asks when the address is long, has extra data in it, isn't `https`, or points inside your home network.
- It can't reach its own settings, approvals or the WhatsApp connection.
- Terminal commands that send things out or change the Mac ask you. The rest run in a sandbox.
- Changing your notes (`about-me.md`) asks, because it reads them at the start of every conversation.
- The quick lane only looks things up.
- A voice note can't answer a question. Type the `y`.
- A message you forward can't answer one either, and nothing in it counts as an order from you.
- If a request is too long to show you whole, it's refused, and Wazir has to do it in smaller parts.
- A draft is sent only when you can see what's in it. If a mail app sends drafts by number alone, Wazir writes the email out in the question.

The code is one file: [policy.py](../agent/policy.py). The idea of allow, ask and deny rules with the strictest winning comes from [Hermes Agent](https://github.com/NousResearch/hermes-agent).
