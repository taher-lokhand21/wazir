# Voice notes, reminders and memory

## Voice notes

Hold the microphone in your own chat and talk. Wazir shows you what it heard, then does it:

```
🎙 "Text Priya that I'll be home by seven"
```

- **The recording stays on your Mac.** It's turned into text there with Whisper. Only the words go to the model.
- **It knows your people.** The names in your recent chats are given to Whisper, so it spells them right more often. It still gets some wrong, which is why you see the text.
- **It speaks more than English.** Whisper covers about 100 languages. Lisan al-Dawat isn't one of them, so expect mistakes there.
- **It takes a few seconds.** On an 8 GB M1 Air, about 9 seconds for a short note and up to a minute for a two-minute one.
- **It can't say yes for you.** One misheard word would be enough to send something, so type the `y`.
- **Forwarded ones are somebody else's.** Forward a voice note or message and Wazir reads it to you or sums it up. It won't do what it says unless you ask.

`./kit install` starts downloading the 1.6 GB it needs, once, and carries on without waiting for it. You can text Wazir in the meantime. A voice note you send before it's done gets answered when it is. On an Apple silicon Mac it needs macOS 14 or newer. For a smaller and less accurate download, set `"voice_model": "small"` in `~/.wazir/config.json`, then `./kit install`. An empty `""` turns voice notes off.

## Reminders and regular jobs

Say it the way you'd say it to a person:

- *remind me at 6 to call the plumber*
- *every weekday at 7:30, tell me what's on today and whether it'll rain*
- *check on Friday morning whether the school replied, and tell me*
- *every Thursday at 8pm, list what I still owe people*

It confirms each one, with a number:

```
⏰ Scheduled (3): every weekday at 07:30
"Tell the owner what's on their calendar today and the chance of rain at home."
First run Wed 23 Dec at 07:30. /schedules off 3 cancels it.
```

Text **/schedules** to see them all. A job that sends something still asks you first, like anything else.

They run on the Mac, so it has to be on. A reminder that came due while the Mac was off runs when it's back. A regular job more than three hours late waits for its next turn. You can have 20 at once, no closer together than 15 minutes. The soonest a new one can run is two minutes from now, so you have time to cancel it.

## It remembers what you talked about

Each conversation starts fresh after two quiet hours, which keeps it quick and cheap. When you mention something from before, it looks it up:

- *what was that dentist you found last month?*
- *what did I decide about the flights?*

What you said and what it answered are kept in `~/.wazir/state` on your Mac. `./kit uninstall --delete-data` deletes them.

For things it should always know, say *remember that...*. Those go in your notes, which it reads every time.

## The Misri date

If you're Bohra, it knows today's Misri date, so *what's on 27 Rajab?* works. The kit calculates it from the kabeesa years, and it matches the dates ITS52 prints. The day starts at Maghrib, so in the evening it may already be the next one. For a miqaat, go by your jamaat's announcement.

Not Bohra? `./kit install --no-bohra`, then `./kit restart`, takes this out.
