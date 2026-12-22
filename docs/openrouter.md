# Run it on OpenRouter

[OpenRouter](https://openrouter.ai) is one account and one key that reach hundreds of AI models from many companies, Anthropic's Claude and Alibaba's Qwen among them. You put credit in up front, and each message Wazir handles takes a little of it. On the kit's default model a typical message costs under a cent ([the math](#what-it-costs)).

You don't need to have used an API before. Each step says where to click and what to paste.

## Why use it, and what you give up

On OpenRouter, Wazir still runs Claude Code. The answers come through your OpenRouter account in place of your Claude login.

Pick it over a Claude plan if:

- **You don't want a subscription.** Nothing renews. For 20 messages a day on the default model, we estimate $0.60 to about $4 a month. The cheapest Claude plan that includes Claude Code is $20.
- **You want a model a Claude plan doesn't offer,** such as Qwen or OpenAI's gpt-oss.

What you give up ([full comparison](plans.md)):

- **Google Calendar and the other claude.ai connectors.** They only load on a Claude plan.
- **Gmail needs gmail-mcp.** [Set it up](apps.md#several-google-accounts-or-no-claude-plan) to get Gmail and Drive back. It doesn't do Calendar.
- **Chrome and web search.** It can still open a web page when it has the address.
- **More "y" questions.** On a Claude plan, an automatic check from Anthropic lets routine shell commands and web addresses through. OpenRouter has no such check, so more of those wait for your "y" on WhatsApp.
- **One more company in the path.** OpenRouter hands each message to the company hosting the model. [Step 5](#5-zero-data-retention-and-why-its-generally-safer) limits which hosts it may use.

Wazir has to be installed first ([set it up](../README.md#set-it-up)). Do steps 1 to 3 in a browser on the agent's Mac, because that's where you'll paste the key. Sign out of OpenRouter in that browser when you're done.

## 1. Make an account

Go to [openrouter.ai](https://openrouter.ai), click **Sign up**, and follow the steps on screen.

## 2. Add credit

1. Open [Settings > Credits](https://openrouter.ai/settings/credits) and click **Add Credits**.
2. Choose $5, the smallest amount OpenRouter's docs mention.
3. Pay by card. OpenRouter adds a fee of 5.5%, at least $0.80, so $5 of credit costs $5.80 and $10 costs $10.80, before any tax. *Checked 21 December 2026.*
4. Leave auto top-up off. With it on, OpenRouter charges your card again whenever your balance drops below a level you set. With it off, the most you can spend is what you put in.

Unused credit can be refunded within 24 hours of buying it; the fee can't. OpenRouter's terms also let it expire credit you haven't used after a year, so don't buy far ahead.

### What it costs

Models charge per token, a small piece of a word. There's one price for what goes in and another for what comes out. Each request Wazir sends to the model repeats its instructions, about 6,400 tokens, along with everything said so far in the conversation, tool results included. A typical request is 6,000 to 20,000 tokens in and about 500 out.

Here is one request on the default model, Claude Haiku 5.5:

```
 6,000 tokens in  × $0.10 per million = $0.0006
   500 tokens out × $0.50 per million = $0.00025
                                 total  $0.00085

20,000 tokens in  × $0.10 per million = $0.002
   500 tokens out × $0.50 per million = $0.00025
                                 total  $0.00225
```

So $1 covers roughly 440 to 1,170 requests. The same sum for other models:

| Model | Per million tokens in / out | One request, 6,000 in | One request, 20,000 in |
|---|---|---|---|
| `anthropic/claude-haiku-5.5` (the kit's default) | $0.10 / $0.50 | $0.00085 | $0.00225 |
| `anthropic/claude-sonnet-5.5` (smarter) | $2 / $10 | $0.017 | $0.045 |
| `qwen/qwen4-35b-a3b` | $0.02 / $0.15 | $0.000195 | $0.000475 |
| `openai/gpt-oss-120b` | $0.09 / $0.36 | $0.00072 | $0.00198 |

*Prices from OpenRouter's [public model list](https://openrouter.ai/api/v1/models), with 500 tokens out. Checked 21 December 2026.*

Qwen and gpt-oss each have many hosts, and the host that answers sets the price. Qwen's hosts charge $0.02 to $0.12 in and $0.15 to $0.72 out. For gpt-oss the range is $0.03 to $0.35 in and $0.15 to $0.95 out. The table uses the price OpenRouter lists for the model.

A message to Wazir often takes more than one request, because every tool it uses means another round trip to the model. Say you send 20 messages a day and each takes three requests. That's 1,800 requests a month, or $1.53 to $4.05 on Haiku.

Caching brings it down. Claude Code reuses the unchanged start of a conversation, and Haiku charges $0.01 per million tokens to read that part back, a tenth of the normal price. When we measured one message that had Wazir look something up and then send it, the whole job cost $0.001 on Haiku ([measured here](plans.md#why-its-cheap-to-run)). At 20 messages a day that's 600 a month, or $0.60. So $5 of credit lasts between one and eight months.

Long conversations cost more. Once a single request carries more than 100,000 tokens, Haiku's price rises to $0.50 in and $2.50 out per million. Text **/new** when you change subject.

OpenRouter's [Activity page](https://openrouter.ai/activity) shows what you've spent, by model and by key.

## 3. Make a key with a spending cap

A key is a long password that lets a program spend your OpenRouter credit. Wazir needs one.

1. Open [Settings > API Keys](https://openrouter.ai/settings/keys) and create a new key.
2. Name it `wazir`.
3. Under **Key limit**, set **Credit limit** to $5 and its reset to monthly. The key can then spend at most $5 a month, however much credit you add later.
4. Create the key and copy it straight away. OpenRouter shows it only once. It starts with `sk-or-v1-`.
5. Go on to the next step with the key still on your clipboard. Don't save it in a note or send it to yourself in a chat.

Why the cap matters:

- **A leaked key can only spend up to the cap.** After that, OpenRouter refuses it with "Key limit exceeded" until the month resets or you raise the limit.
- **You can cancel a key any time.** Delete it on the same page and it stops working. Make a new one and run `./kit key openrouter` again.

OpenRouter recommends a limit on every key. It also emails you if it finds your key exposed somewhere, such as a public GitHub project.

## 4. Give the key to the Mac

Privacy first? Do [step 5](#5-zero-data-retention-and-why-its-generally-safer) before this one. Wazir starts sending your messages to OpenRouter at the end of this step.

On the agent's Mac, open Terminal (press **⌘ Space**, type **Terminal**, press Return) and run:

```bash
cd ~/wazir
./kit key openrouter
```

A box titled **Wazir** opens on the screen. It says: *Paste your OpenRouter key. It goes straight into your Mac's Keychain, and the agent never sees it.* Press **⌘V**, then click **OK**. The key shows as dots.

Terminal answers `✅ Saved in Keychain. Run ./kit restart`. You can skip that restart, because the next command restarts Wazir anyway.

The key now sits in the Mac's Keychain under the name `wazir-openrouter`. Each time Wazir starts Claude Code, the kit reads the key from there and hands it to Claude Code, which sends it to OpenRouter with each request. The agent's own shell commands are kept away from it.

Now switch Wazir over:

```bash
./kit brain openrouter
```

This sets the model to `anthropic/claude-haiku-5.5` and restarts Wazir. You'll see `✅ Settings for <your name>: OpenRouter, anthropic/claude-haiku-5.5`. To start on another model, add `--model` and its name:

```bash
./kit brain openrouter --model qwen/qwen4-35b-a3b
```

Then check:

```bash
./kit doctor
```

Look for `✅ OpenRouter key: saved in Keychain`. The doctor only checks that a key is saved. To see that it works, text Wazir in your own chat, or run `./kit demo`, which tries the same agent in Terminal.

**Connected over SSH?** `./kit key` stops and says *Saving a key has to happen on this Mac's own screen.* Open that screen from your main Mac: in Finder, choose Go > Connect to Server and type `vnc://` followed by the agent Mac's name. Screen Sharing has to be on in the agent Mac's System Settings > General > Sharing ([more](main-computer.md#see-its-screen)). Run the command in Terminal there.

## 5. Zero Data Retention, and why it's generally safer

**What it is.** A model on OpenRouter often has several hosts, and some keep a copy of what you send for a while. With Zero Data Retention (ZDR) turned on, OpenRouter only sends your messages to hosts that have agreed not to store prompts or answers once they've processed them.

**Turn it on:**

1. Open OpenRouter's [privacy settings](https://openrouter.ai/settings/privacy).
2. Turn on ZDR for each model group. There are five: Anthropic, OpenAI, Google, SpaceXSI and All other models. The Anthropic one covers the default model. Turning on all five is simplest.
3. Where it asks about Safety Retention, choose **ZDR only**. A Safety Retention host may keep prompts from any request to look for abuse.
4. Leave off the setting that allows hosts that may train on your data. It has separate switches for paid and free models.
5. Two of OpenRouter's own options stay off unless you turn them on: logging your prompts so you can read them back, and a 1% discount for letting OpenRouter use them. Leave both off.

These settings belong to your account, so they cover every key and Wazir needs no change.

**What changes for the default model.** Anthropic's own host isn't on the zero-retention list, so Haiku runs on Google Vertex or Amazon Bedrock instead, at the same price. OpenRouter's [Claude Code page](https://openrouter.ai/docs/cookbook/coding-agents/claude-code-integration) only guarantees Claude Code on Anthropic's own host. After you turn ZDR on, text Wazir once or run `./kit demo` to make sure it still answers.

### What it doesn't promise

ZDR means fewer companies keep a copy of your messages. Some things stay true with it on:

- **Your message still travels.** It goes from your Mac to OpenRouter, then on to the host, such as Google or Amazon, which runs the model on it.
- **The host sees the content while it works.** It has to, to answer.
- **You rely on their word.** OpenRouter's labels come from each host's published policy and OpenRouter's agreements with them. Nobody outside can watch what a host does. When OpenRouter can't confirm a host's policy, it marks that host as one that keeps and trains on data.
- **Terms change.** A host can change its policy. Google did on 18 October 2026: its own models on Vertex now use Safety Retention, which lets Google keep flagged prompts for up to 90 days.
- **OpenRouter keeps details about each request,** without the text: when it was sent, which model answered, how many tokens it used and how long it took.
- **One exception covers everyone.** OpenRouter announced that from 27 October 2026 it screens all requests, ZDR ones included, for child sexual abuse material, and keeps flagged content for review and legal reporting.
- **It only covers the model.** Wazir's copy of your WhatsApp messages stays on the Mac, and apps you connect, like Gmail, follow their own rules ([where your data goes](privacy.md)).

### The catch: Wazir needs tools

Wazir does everything through tools, such as searching your email or sending a WhatsApp message. With ZDR on, a model can only run on its zero-retention hosts, and for some models none of those hosts handle tools.

OpenRouter may then refuse the request. Wazir replies with "That failed:" and the error; one form it takes is `404 No endpoints found that support tool use`. OpenRouter's [routing docs](https://openrouter.ai/docs/guides/routing/provider-selection#requiring-providers-to-support-all-parameters) also describe a quieter outcome: when no host left can handle tools, the request goes ahead without them, and Wazir answers without looking anything up.

### Check a model before you switch

Every model has a public list of its hosts, for example [Haiku's](https://openrouter.ai/api/v1/models/anthropic/claude-haiku-5.5/endpoints). A host that takes tools has `"tools"` under `supported_parameters`. That list doesn't say which hosts keep data, so OpenRouter publishes a second one: [every zero-retention host](https://openrouter.ai/api/v1/endpoints/zdr). Both are long. This command reads them for you, with no key or account. Copy the whole box into Terminal on any Mac, and change the model name on the first line:

```bash
MODEL=anthropic/claude-haiku-5.5
osascript -l JavaScript - "$MODEL" <<'END'
ObjC.import("Foundation")
function get(url) {
  const data = $.NSData.dataWithContentsOfURL($.NSURL.URLWithString(url))
  return data.isNil() ? {} : JSON.parse($.NSString.alloc.initWithDataEncoding(data, 4).js)
}
function run(argv) {
  const model = argv[0]
  const hosts = (get("https://openrouter.ai/api/v1/models/" + model + "/endpoints").data || {}).endpoints
  if (!hosts) return "OpenRouter has no model called " + model
  const zdr = (get("https://openrouter.ai/api/v1/endpoints/zdr").data || []).filter(e => e.model_id === model)
  return hosts.map(e => {
    const z = zdr.find(x => x.tag === e.tag)
    return e.tag + ": tools " + (e.supported_parameters.includes("tools") ? "yes" : "NO")
      + ", zero retention " + (!z ? "no" : z.safety_retention ? "only with Safety Retention allowed" : "yes")
  }).join("\n")
}
END
```

It prints one line per host:

```
google-vertex/global: tools yes, zero retention yes
claude-on-aws: tools yes, zero retention no
azure/global: tools yes, zero retention no
anthropic: tools yes, zero retention no
amazon-bedrock: tools yes, zero retention yes
```

With ZDR on, you need at least one line that says **tools yes, zero retention yes**.

### What we found

| Model | Hosts | Zero-retention hosts that take tools |
|---|---|---|
| `anthropic/claude-haiku-5.5` | 5 | 2: Google Vertex and Amazon Bedrock |
| `anthropic/claude-sonnet-5.5` | 5 | 2: Google Vertex and Amazon Bedrock |
| `qwen/qwen4-35b-a3b` | 17 | 13. The cheapest charges $0.02 in, $0.15 out per million |
| `openai/gpt-oss-120b` | 19 | 15. The cheapest charges $0.03 in, $0.15 out per million |
| `deepseek/deepseek-chat-v3-0324` | 2 | None. Its one zero-retention host doesn't take tools, so Wazir can't use it with ZDR on |

Across OpenRouter, 178 of the 284 models that list tool support had at least one zero-retention host that takes tools. Another 30 qualify only if you allow Safety Retention. *Checked 21 December 2026, from OpenRouter's public lists.*

## 6. Switch models, or go back

Model names are the IDs on [openrouter.ai/models](https://openrouter.ai/models). Each model's page shows its ID under the title, with a copy button. Check the model first ([above](#check-a-model-before-you-switch)), then:

```bash
./kit brain openrouter --model qwen/qwen4-35b-a3b
```

`./kit brain openrouter` with no `--model` puts it back on `anthropic/claude-haiku-5.5`. OpenRouter only promises that Claude Code works on Anthropic's own host. Other models often work in it; try a new one with `./kit demo` before you rely on it.

To go back to your Claude plan:

```bash
./kit brain claude
```

Claude Code on the Mac has to be signed in to your Claude account for this; `./kit doctor` tells you if it isn't. The OpenRouter key stays in the Keychain, so coming back later takes only `./kit brain openrouter`. To stop the key working anywhere, delete it on OpenRouter's [keys page](https://openrouter.ai/settings/keys).

## If something goes wrong

| What you see | Why | Fix |
|---|---|---|
| Wazir replies *Couldn't start: no OpenRouter key saved; run ./kit key openrouter* | No key in the Keychain | `./kit key openrouter` on the Mac's own screen, then `./kit restart` |
| *That failed:* with a 402 error | Your credit ran out | Add credit on [Settings > Credits](https://openrouter.ai/settings/credits), then text it again |
| *That failed:* with 403 and "Key limit exceeded" | The key reached its cap | Wait for the monthly reset, or raise the **Credit limit** on the key's page |
| *That failed:* with 401, such as "Invalid API key" or "API key expired" | The key is wrong or no longer valid | Make a new key, then repeat [step 4](#4-give-the-key-to-the-mac) |
| *That failed:* with `404 No endpoints found that support tool use`, or answers that never look anything up | With ZDR on, no host for this model takes tools | [Check the model](#check-a-model-before-you-switch) and switch to one that passes, or go back with `./kit brain openrouter` |

`./kit logs` shows the last lines of Claude Code's log on the Mac. OpenRouter's [Activity page](https://openrouter.ai/activity) shows each model and key you've used and what it cost.

## Pages this relies on

- OpenRouter [FAQ](https://openrouter.ai/docs/faq): fees, the $5 purchase, refunds, credit expiry, what OpenRouter logs
- [Pricing](https://openrouter.ai/pricing): the 5.5% fee and prompt caching on pay-as-you-go
- [Authentication](https://openrouter.ai/docs/api_reference/authentication): making a key, credit limits, exposed keys, 401 messages
- [Capping agent keys](https://openrouter.ai/docs/guides/best-practices/capping-shared-agent-keys): the **Key limit** fields and "Key limit exceeded"
- [Zero Data Retention](https://openrouter.ai/docs/guides/features/zdr): data policy tiers, the five model groups, Safety Retention, the CSAM exception
- [Data collection](https://openrouter.ai/docs/guides/privacy/data-collection) and [Provider logging](https://openrouter.ai/docs/guides/privacy/provider-logging): what OpenRouter and hosts keep, and the training setting
- [Provider routing](https://openrouter.ai/docs/guides/routing/provider-selection) and [Errors](https://openrouter.ai/docs/api_reference/errors-and-debugging)
- [Claude Code with OpenRouter](https://openrouter.ai/docs/cookbook/coding-agents/claude-code-integration)
- The public [model list](https://openrouter.ai/api/v1/models): prices and tool support
- Each model's host list, such as [Haiku's](https://openrouter.ai/api/v1/models/anthropic/claude-haiku-5.5/endpoints), and the [zero-retention list](https://openrouter.ai/api/v1/endpoints/zdr)
