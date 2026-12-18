# AstraDesk Agent

A Jarvis like personal assistant for your desktop and phone, built by
Aryanmouli Cherupalli. Talk to it in plain words. It understands the
command, plans the tool call, uses its tools, verifies the real result
against stored state, and reports back. Gemini governs general questions
when a key is present. With no key it runs in a clearly labelled offline
demo mode and every local tool still works.

## Who it helps

Anyone who wants one calm assistant that remembers what matters, asks
before anything risky, and never claims a job is done until it checked.

## What it does

1. **Memory that persists.** `remember my city is Glassboro`, then
   `what do you remember` views it, `forget city` removes one item, and
   `clear all memory` wipes it after your approval. Stored locally in
   `~/.astradesk/state.json` on desktop and on device on mobile.
2. **Approval inbox.** Sending, deleting, paying, sharing and similar
   actions never run straight through. They wait in an inbox with a risk
   label and a plain consequence line. One tap or one command approves,
   edits, rejects, or snoozes them, and stale requests expire after 48
   hours.
3. **Live verification before done.** Every change is re-read from stored
   state and checked before AstraDesk calls it done. Reality wins over
   the agent's own report, and failures are reported plainly.
4. **Reminders and recurring tasks in plain language.**
   `remind me to call Sam tomorrow at 10am`, `every day at 9am drink
   water`, `list reminders`, `cancel reminder 1`.
5. **Voice in and voice out where the platform allows.** The web app uses
   your browser voice for input and spoken replies. The desktop uses the
   platform speech engine for output and an optional recognizer for
   input. Typed fallback works everywhere.
6. **File and web research summaries that cite sources.**
   `summarize file notes.txt` quotes real lines with line numbers.
   `research https://example.com` summarizes the page it actually read
   and cites the address. Missing files and unreadable pages are reported,
   never invented.
7. **Daily briefing.** `briefing` covers open tasks, reminders due and
   upcoming, open follow ups, approvals waiting, and what it remembers.
8. **Follow up tracking.** `follow up with Priya about the demo` stays
   open, surfaces in the briefing, and closes only when you say
   `close follow up 1`.

Plus tasks (`add task`, `list tasks`, `done task 1`) and safe calculation
(`calculate 128 * 46`).

## Example session (real local run, offline demo mode)

```text
$ python cli.py "remember my city is Glassboro"
[offline demo mode (no GEMINI_API_KEY set)] tool=remember verified=True
Remembered. Your city is Glassboro.

$ python cli.py "every day at 9am drink water"
[offline demo mode (no GEMINI_API_KEY set)] tool=add_reminder verified=True
Reminder set: drink water at 2026-12-19 09:00, repeating daily.

$ python cli.py "send email to priya@example.com about the demo"
[offline demo mode (no GEMINI_API_KEY set)] tool=request_approval verified=True
That needs your yes first, so I placed it in the approval inbox instead of doing it.
Approval f8eea1e3 [medium risk]: send email to priya@example.com about the demo
Consequence: A message would leave this device and reach another person.

$ python cli.py "briefing"
[offline demo mode (no GEMINI_API_KEY set)] tool=briefing verified=True
Daily briefing for Friday 2026-12-18 (offline demo mode (no GEMINI_API_KEY set)):
Tasks: 1 open: finish the launch report
Reminders due now: 0.
Upcoming reminders: 2.
Open follow ups: 1: Priya
Approvals waiting on you: 1.
Remembered for you: city is Glassboro
```

The full trial session lives in `examples/trial-session.txt`.

## Run it on desktop

Download `AstraDesk.exe` from the Releases page of this repository and
double click it. No install needed. The exe is unsigned, so Windows
SmartScreen may ask you to confirm the first time. Choose More info, then
Run anyway.

From source, with Python 3.12 and nothing else to install:

```bash
cd desktop
python app.py          # desktop window
python cli.py "briefing"
python cli.py          # interactive session
python cli.py --speak "briefing"
python cli.py --listen # voice input where a recognizer is installed
```

For live Gemini answers, set your free key as an environment variable
before launching. The key is never stored in code or state.

```powershell
$env:GEMINI_API_KEY = "your key here"
.\AstraDesk.exe
```

```bash
export GEMINI_API_KEY="your key here"
python cli.py "why is the sky blue"
```

## Run it on mobile and web

Download `AstraDesk.apk` from the Releases page of this repository and
install it on Android. The build is signed with a debug key, so Android
may ask you to allow installing from your browser or files the first
time. Paste your free Gemini key inside the app for live answers. The
key stays on your device.

From source:

```bash
npm install
npm run web       # web version in your browser
npm run android   # Android through Expo
npm test          # mobile engine tests
npm run typecheck
npm run lint
```

## How it works

The desktop agent is Python standard library only: a plain language
parser, a tool set, a JSON store, an approval gate for risky actions,
and a verification step that re-reads stored state after every change.
The mobile and web app shares the same tool logic in JavaScript with
state persisted on device. Gemini answers general questions through an
environment key on desktop and web, or a key you paste on mobile. No key
means labelled offline demo mode, never a pretend answer.

## Tests

```bash
python -m pytest tests/test_agent.py -q   # 14 desktop tests
npm test                                  # 7 mobile engine tests
```

Both suites exercise memory, approvals including edit, snooze, reject
and expiry, reminders, follow ups, briefing, calculation safety, cited
summaries, Gemini governing with a test transport, honest offline
fallback, and voice fallbacks.

## Tech

Python 3.12 standard library, Tkinter desktop window, PyInstaller Windows
exe through GitHub Actions, Expo and React Native for Android and web,
Gemini API for live answers.

## License

MIT License. Copyright (c) 2026 Aryanmouli Cherupalli.
