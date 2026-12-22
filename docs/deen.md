# Deen questions

Wazir is set up for Dawoodi Bohras out of the box. Ask it something about Deen and it finds the answer in the Sahifa, *Sahifat al-Salaat wa-l-Ibadaat*, on [Al-Ishraaq](https://alishraaq.com):

- *what are the qasar rules?*
- *is shrimp halal?*
- *musafir namaz ketli rakat?*

You get the passages, the page they're printed on, and a link to read the rest.

**No AI writes the answer.** Al-Ishraaq's search, which uses AI to pick the passages that fit, returns them and the kit puts them in your chat, word for word. Wazir's own AI is only told which chapters were sent. It is told never to give a ruling, reword one or fill a gap. If the Sahifa doesn't say, you're told that, with the nearest chapters. For your own situation, ask your Aamil Saheb.

## Connect it

Al-Ishraaq is for mumineen with an ITS number, so each person connects with their own sign-in. On the Mac:

```bash
./kit sahifa
```

Al-Ishraaq opens. Sign in if it asks, and press **Allow**. The key goes in this Mac's Keychain, where the AI can't see it. It works for these questions and nothing else, up to 60 a day.

> If it says Al-Ishraaq isn't taking questions from Wazir, that side isn't switched on yet. Everything else works without it, and you can [search the Sahifa there yourself](https://alishraaq.com/sahifa).

To disconnect: `./kit sahifa --off`, then **Disconnect** at [alishraaq.com/connect/wazir](https://alishraaq.com/connect/wazir).

Al-Ishraaq gets your question and that it came from your key. It doesn't log the question. To pick passages it sends the question, without your name, to an AI host that doesn't keep it. The passages also go into Wazir's memory of the conversation, on your Mac.

## The Misri date

Wazir knows today's Misri date, so *what's on 27 Rajab?* works. The kit calculates it from the Fatimid calendar. The day starts at Maghrib, so in the evening it may already be the next one. For a miqaat, go by your jamaat's announcement.

## Not Bohra?

```bash
./kit install --no-bohra
./kit restart
```

That removes the Sahifa, the Misri date and the community words from voice notes. The rest is the same.
