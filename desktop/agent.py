"""AstraDesk Agent core.

A general personal assistant for the desktop, written by Aryanmouli
Cherupalli. It understands plain language commands, plans the tool call,
uses its tools, verifies the real result against stored state, and reports
back. Gemini governs general questions and intent help when a
GEMINI_API_KEY environment variable is present. With no key it runs in a
clearly labelled offline demo mode and every local tool still works.

Standard library only. No key is ever stored in code or state.
"""

from __future__ import annotations

import ast
import html
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
import uuid
from datetime import datetime, timedelta
from pathlib import Path

APP_NAME = "AstraDesk Agent"
AUTHOR = "Aryanmouli Cherupalli"
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
APPROVAL_TTL_HOURS = 48

# Tools Gemini is allowed to suggest. Anything outside this list is ignored
# and the offline parser decides instead.
ALLOWED_TOOLS = {
    "remember", "show_memory", "forget", "add_task", "list_tasks",
    "complete_task", "add_reminder", "list_reminders", "cancel_reminder",
    "add_followup", "list_followups", "close_followup", "briefing",
    "calculate", "summarize_file", "research_url", "list_approvals",
    "approve", "reject", "snooze", "edit_approval", "help", "answer",
}

RISKY_PATTERNS = [
    (r"\b(send|email|message|text)\b.*\b(to|@)\b", "medium",
     "A message would leave this device and reach another person."),
    (r"\b(delete|erase|wipe|clear all|remove all)\b", "high",
     "Data would be permanently removed and cannot be undone."),
    (r"\b(pay|buy|purchase|order|book)\b", "high",
     "Money could be spent or a booking could be made in your name."),
    (r"\b(share|publish|post|upload)\b", "medium",
     "Content would become visible to other people."),
    (r"\b(shutdown|restart|log out|sign out)\b", "medium",
     "Your current session or device state would change."),
]


def _now() -> datetime:
    return datetime.now().astimezone()


def _stamp(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def default_home() -> Path:
    override = os.environ.get("ASTRADESK_HOME", "").strip()
    if override:
        return Path(override).expanduser()
    return Path.home() / ".astradesk"


class Store:
    """JSON state on disk. Every mutation is re-read to verify it landed."""

    def __init__(self, path: Path | None = None):
        self.path = path or (default_home() / "state.json")
        self.state = self._load()

    def _blank(self) -> dict:
        return {"preferences": {}, "tasks": [], "reminders": [],
                "approvals": [], "followups": [], "notes": []}

    def _load(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            blank = self._blank()
            for key in blank:
                if key in data:
                    blank[key] = data[key]
            return blank
        except (OSError, ValueError):
            return self._blank()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def verify(self, check) -> bool:
        """Reality wins: re-read the file and check the change is really there."""
        fresh = Store.__new__(Store)
        fresh.path = self.path
        fresh.state = fresh._load()
        try:
            return bool(check(fresh.state))
        except Exception:
            return False


class Gemini:
    """Optional Gemini governing layer. Key comes from the environment only."""

    def __init__(self, transport=None):
        self.key = os.environ.get("GEMINI_API_KEY", "").strip()
        self.transport = transport  # injectable for tests

    @property
    def live(self) -> bool:
        return bool(self.key)

    def ask(self, prompt: str) -> str | None:
        if not self.key:
            return None
        if self.transport is not None:
            return self.transport(prompt)
        url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
               f"{GEMINI_MODEL}:generateContent")
        body = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode()
        request = urllib.request.Request(
            url, data=body, method="POST",
            headers={"Content-Type": "application/json", "x-goog-api-key": self.key})
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                payload = json.loads(response.read().decode("utf-8"))
            return payload["candidates"][0]["content"]["parts"][0]["text"]
        except Exception:
            return None


def safe_calculate(expression: str) -> float:
    tree = ast.parse(expression, mode="eval")
    allowed = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant,
               ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Mod, ast.Pow,
               ast.USub, ast.UAdd, ast.Load)
    for node in ast.walk(tree):
        if not isinstance(node, allowed):
            raise ValueError("only plain arithmetic is allowed")
        if isinstance(node, ast.Constant) and not isinstance(node.value, (int, float)):
            raise ValueError("only numbers are allowed")
    return eval(compile(tree, "<calc>", "eval"), {"__builtins__": {}}, {})


def extractive_summary(text: str, max_sentences: int = 4) -> list[tuple[int, str]]:
    """Pick the most informative real sentences, each with its line number."""
    lines = [(i + 1, ln.strip()) for i, ln in enumerate(text.splitlines()) if ln.strip()]
    sentences: list[tuple[int, str]] = []
    for lineno, line in lines:
        for part in re.split(r"(?<=[.!?])\s+", line):
            part = part.strip()
            if len(part) >= 40:
                sentences.append((lineno, part))
    if not sentences:
        return [(n, ln) for n, ln in lines[:max_sentences]]
    words = re.findall(r"[a-z]{4,}", text.lower())
    freq: dict[str, int] = {}
    for word in words:
        freq[word] = freq.get(word, 0) + 1
    scored = []
    for index, (lineno, sentence) in enumerate(sentences):
        score = sum(freq.get(w, 0) for w in re.findall(r"[a-z]{4,}", sentence.lower()))
        scored.append((score, index, lineno, sentence))
    top = sorted(scored, reverse=True)[:max_sentences]
    return [(lineno, sentence) for _, _, lineno, sentence in sorted(top, key=lambda x: x[1])]


class AstraDesk:
    def __init__(self, store: Store | None = None, gemini: Gemini | None = None,
                 fetcher=None):
        self.store = store or Store()
        self.gemini = gemini or Gemini()
        self.fetcher = fetcher  # injectable for tests

    @property
    def mode(self) -> str:
        return "live (Gemini governing)" if self.gemini.live else "offline demo mode (no GEMINI_API_KEY set)"

    # ---------- helpers ----------
    def _result(self, tool: str, reply: str, verified: bool = True) -> dict:
        return {"tool": tool, "reply": reply, "verified": verified, "mode": self.mode}

    def _expire_approvals(self) -> int:
        now = _now()
        expired = 0
        for item in self.store.state["approvals"]:
            if item["status"] == "pending" and datetime.fromisoformat(item["expires_at"]) < now:
                item["status"] = "expired"
                expired += 1
        if expired:
            self.store.save()
        return expired

    def _new_approval(self, action: str, risk: str, consequence: str) -> dict:
        item = {
            "id": uuid.uuid4().hex[:8],
            "action": action,
            "risk": risk,
            "consequence": consequence,
            "status": "pending",
            "created_at": _stamp(_now()),
            "expires_at": _stamp(_now() + timedelta(hours=APPROVAL_TTL_HOURS)),
            "snoozed_until": None,
        }
        self.store.state["approvals"].append(item)
        self.store.save()
        verified = self.store.verify(
            lambda s: any(a["id"] == item["id"] and a["status"] == "pending"
                          for a in s["approvals"]))
        return self._result(
            "request_approval",
            f"That needs your yes first, so I placed it in the approval inbox "
            f"instead of doing it.\nApproval {item['id']} [{risk} risk]: {action}\n"
            f"Consequence: {consequence}\n"
            f"Say approve {item['id']}, edit approval {item['id']} to ..., "
            f"reject {item['id']}, or snooze {item['id']}. "
            f"It expires in {APPROVAL_TTL_HOURS} hours if untouched.",
            verified)

    def _find_approval(self, ref: str) -> dict | None:
        pending = [a for a in self.store.state["approvals"] if a["status"] == "pending"]
        if ref.isdigit() and 1 <= int(ref) <= len(pending):
            return pending[int(ref) - 1]
        for item in pending:
            if item["id"].startswith(ref.lower()):
                return item
        return None

    # ---------- main entry ----------
    def handle(self, text: str) -> dict:
        command = (text or "").strip()
        if not command:
            return self._result("help", "Tell me what to do in plain words. Say help for examples.")
        self._expire_approvals()
        lower = command.lower()

        # Approval decisions first, so "approve x" never becomes a risky action.
        match = re.match(r"(approve|reject|snooze)\s+(\S+)$", lower)
        if match:
            return self._decide(match.group(1), match.group(2))
        match = re.match(r"edit approval\s+(\S+)\s+to\s+(.+)$", command, re.I)
        if match:
            return self._edit_approval(match.group(1), match.group(2).strip())
        if re.search(r"\b(approvals|approval inbox|pending approvals)\b", lower):
            return self._list_approvals()

        # Memory
        match = re.match(r"remember (?:that )?(?:my )?(.+?) (?:is|are) (.+)$", command, re.I)
        if match:
            return self._remember(match.group(1).strip().lower(), match.group(2).strip())
        match = re.match(r"remember (?:that )?(.+)$", command, re.I)
        if match:
            return self._remember("note", match.group(1).strip())
        if re.search(r"\b(what do you remember|show memory|my preferences|view memory)\b", lower):
            return self._show_memory()
        match = re.match(r"forget (?:my )?(.+)$", command, re.I)
        if match and "everything" not in lower and "all" not in lower:
            return self._forget(match.group(1).strip().lower())

        # Reminders before tasks ("remind me to..." contains no task word, safe)
        if re.match(r"(remind me|set (a )?reminder|every (day|week|morning))", lower):
            return self._add_reminder(command)
        if re.search(r"\b(list|show) reminders\b", lower):
            return self._list_reminders()
        match = re.match(r"cancel reminder\s+(\d+)$", lower)
        if match:
            return self._cancel_reminder(int(match.group(1)))

        # Follow ups
        match = re.match(r"follow up with (.+?)(?: about (.+))?$", command, re.I)
        if match:
            return self._add_followup(match.group(1).strip(), (match.group(2) or "").strip())
        if re.search(r"\b(list|show) follow ?ups\b", lower):
            return self._list_followups()
        match = re.match(r"close follow ?up\s+(\d+)$", lower)
        if match:
            return self._close_followup(int(match.group(1)))

        # Tasks
        match = re.match(r"(add task|task)[:\s]+(.+)$", command, re.I)
        if match:
            return self._add_task(match.group(2).strip())
        if re.search(r"\b(list|show) tasks\b", lower):
            return self._list_tasks()
        match = re.match(r"(done|complete|finish) task\s+(\d+)$", lower)
        if match:
            return self._complete_task(int(match.group(2)))

        # Briefing, calculation, research
        if re.search(r"\b(briefing|good morning|plan my day|what is on today)\b", lower):
            return self._briefing()
        match = re.match(r"(calculate|compute|what is|what's)\s+([\d\s\.\+\-\*/%\(\)]+)\??$", lower)
        if match:
            return self._calculate(match.group(2).strip())
        match = re.match(r"summari[sz]e (?:the )?file\s+(.+)$", command, re.I)
        if match:
            return self._summarize_file(match.group(1).strip().strip('"'))
        match = re.match(r"(?:research|read|summari[sz]e)\s+(https?://\S+)$", command, re.I)
        if match:
            return self._research_url(match.group(1).strip())
        if lower in {"help", "what can you do", "commands"}:
            return self._result("help", HELP_TEXT)

        # Risky actions go to the approval inbox, never straight through.
        for pattern, risk, consequence in RISKY_PATTERNS:
            if re.search(pattern, lower):
                return self._new_approval(command, risk, consequence)

        # General questions: Gemini governs when live, honest demo otherwise.
        return self._answer(command)

    # ---------- memory ----------
    def _remember(self, key: str, value: str) -> dict:
        if key == "note":
            note = {"id": uuid.uuid4().hex[:8], "text": value, "at": _stamp(_now())}
            self.store.state["notes"].append(note)
            self.store.save()
            verified = self.store.verify(
                lambda s: any(n["id"] == note["id"] for n in s["notes"]))
            return self._result("remember", f"Remembered: {value}", verified)
        self.store.state["preferences"][key] = value
        self.store.save()
        verified = self.store.verify(lambda s: s["preferences"].get(key) == value)
        return self._result("remember", f"Remembered. Your {key} is {value}.", verified)

    def _show_memory(self) -> dict:
        prefs = self.store.state["preferences"]
        notes = self.store.state["notes"]
        if not prefs and not notes:
            return self._result("show_memory", "My memory of you is empty right now.")
        lines = ["Here is what I remember about you:"]
        lines += [f"- {k}: {v}" for k, v in sorted(prefs.items())]
        lines += [f"- note: {n['text']}" for n in notes]
        lines.append("Say forget <thing> to remove one item, or clear all memory to wipe it (that asks for approval first).")
        return self._result("show_memory", "\n".join(lines))

    def _forget(self, key: str) -> dict:
        prefs = self.store.state["preferences"]
        if key in prefs:
            del prefs[key]
            self.store.save()
            verified = self.store.verify(lambda s: key not in s["preferences"])
            return self._result("forget", f"Forgotten. I no longer store your {key}.", verified)
        return self._result("forget", f"I had nothing stored under {key}, so nothing changed.", True)

    # ---------- tasks ----------
    def _add_task(self, title: str) -> dict:
        task = {"id": uuid.uuid4().hex[:8], "title": title, "done": False,
                "created_at": _stamp(_now())}
        self.store.state["tasks"].append(task)
        self.store.save()
        verified = self.store.verify(lambda s: any(t["id"] == task["id"] for t in s["tasks"]))
        open_count = sum(1 for t in self.store.state["tasks"] if not t["done"])
        return self._result("add_task",
                            f"Task added: {title}. You now have {open_count} open task(s).",
                            verified)

    def _list_tasks(self) -> dict:
        open_tasks = [t for t in self.store.state["tasks"] if not t["done"]]
        if not open_tasks:
            return self._result("list_tasks", "No open tasks. Clean slate.")
        lines = ["Open tasks:"] + [f"{i}. {t['title']}" for i, t in enumerate(open_tasks, 1)]
        return self._result("list_tasks", "\n".join(lines))

    def _complete_task(self, number: int) -> dict:
        open_tasks = [t for t in self.store.state["tasks"] if not t["done"]]
        if not 1 <= number <= len(open_tasks):
            return self._result("complete_task",
                                f"There is no open task {number}. Nothing was marked done.", False)
        task = open_tasks[number - 1]
        task["done"] = True
        task["done_at"] = _stamp(_now())
        self.store.save()
        verified = self.store.verify(
            lambda s: any(t["id"] == task["id"] and t["done"] for t in s["tasks"]))
        return self._result("complete_task", f"Done and verified: {task['title']}", verified)

    # ---------- reminders ----------
    def _add_reminder(self, command: str) -> dict:
        lower = command.lower()
        repeat = "daily" if re.search(r"\bevery (day|morning)\b", lower) else \
            "weekly" if "every week" in lower else "once"
        time_match = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b", lower)
        hour, minute = 9, 0
        if time_match:
            hour = int(time_match.group(1))
            minute = int(time_match.group(2) or 0)
            meridiem = time_match.group(3)
            if meridiem == "pm" and hour < 12:
                hour += 12
            if meridiem == "am" and hour == 12:
                hour = 0
        when = _now().replace(hour=hour % 24, minute=minute, second=0, microsecond=0)
        if "tomorrow" in lower or when <= _now():
            when += timedelta(days=7 if repeat == "weekly" else 1)
        title = re.sub(r"^(remind me to|remind me|set (a )?reminder to|set (a )?reminder|"
                       r"every (day|week|morning)( at)?)\s*", "", command, flags=re.I)
        title = re.sub(r"\b(tomorrow|today|every day|every week|every morning)\b", "", title, flags=re.I)
        title = re.sub(r"\bat \d{1,2}(:\d{2})?\s*(am|pm)?\b", "", title, flags=re.I)
        title = re.sub(r"^\d{1,2}(:\d{2})?\s*(am|pm)\b", "", title, flags=re.I).strip(" .")
        if not title:
            title = "Reminder"
        reminder = {"id": uuid.uuid4().hex[:8], "title": title,
                    "due_at": _stamp(when), "repeat": repeat, "active": True}
        self.store.state["reminders"].append(reminder)
        self.store.save()
        verified = self.store.verify(
            lambda s: any(r["id"] == reminder["id"] and r["active"] for r in s["reminders"]))
        repeat_text = "" if repeat == "once" else f", repeating {repeat}"
        return self._result(
            "add_reminder",
            f"Reminder set: {title} at {when.strftime('%Y-%m-%d %H:%M')}{repeat_text}.",
            verified)

    def _active_reminders(self) -> list[dict]:
        return [r for r in self.store.state["reminders"] if r["active"]]

    def _list_reminders(self) -> dict:
        active = self._active_reminders()
        if not active:
            return self._result("list_reminders", "No active reminders.")
        lines = ["Active reminders:"]
        for i, r in enumerate(active, 1):
            due = datetime.fromisoformat(r["due_at"]).strftime("%Y-%m-%d %H:%M")
            lines.append(f"{i}. {r['title']} at {due} ({r['repeat']})")
        return self._result("list_reminders", "\n".join(lines))

    def _cancel_reminder(self, number: int) -> dict:
        active = self._active_reminders()
        if not 1 <= number <= len(active):
            return self._result("cancel_reminder",
                                f"There is no active reminder {number}. Nothing changed.", False)
        reminder = active[number - 1]
        reminder["active"] = False
        self.store.save()
        verified = self.store.verify(
            lambda s: any(r["id"] == reminder["id"] and not r["active"] for r in s["reminders"]))
        return self._result("cancel_reminder",
                            f"Cancelled and verified: {reminder['title']}", verified)

    def due_reminders(self, at: datetime | None = None) -> list[dict]:
        at = at or _now()
        return [r for r in self._active_reminders()
                if datetime.fromisoformat(r["due_at"]) <= at]

    # ---------- follow ups ----------
    def _add_followup(self, who: str, about: str) -> dict:
        item = {"id": uuid.uuid4().hex[:8], "who": who, "about": about,
                "status": "open", "created_at": _stamp(_now())}
        self.store.state["followups"].append(item)
        self.store.save()
        verified = self.store.verify(
            lambda s: any(f["id"] == item["id"] and f["status"] == "open"
                          for f in s["followups"]))
        suffix = f" about {about}" if about else ""
        return self._result("add_followup",
                            f"Follow up tracked: {who}{suffix}. It stays open until you close it.",
                            verified)

    def _open_followups(self) -> list[dict]:
        return [f for f in self.store.state["followups"] if f["status"] == "open"]

    def _list_followups(self) -> dict:
        open_items = self._open_followups()
        if not open_items:
            return self._result("list_followups", "No open follow ups.")
        lines = ["Open follow ups:"]
        for i, f in enumerate(open_items, 1):
            age = (_now() - datetime.fromisoformat(f["created_at"])).days
            suffix = f" about {f['about']}" if f["about"] else ""
            lines.append(f"{i}. {f['who']}{suffix} (open {age} day(s))")
        return self._result("list_followups", "\n".join(lines))

    def _close_followup(self, number: int) -> dict:
        open_items = self._open_followups()
        if not 1 <= number <= len(open_items):
            return self._result("close_followup",
                                f"There is no open follow up {number}. Nothing closed.", False)
        item = open_items[number - 1]
        item["status"] = "closed"
        item["closed_at"] = _stamp(_now())
        self.store.save()
        verified = self.store.verify(
            lambda s: any(f["id"] == item["id"] and f["status"] == "closed"
                          for f in s["followups"]))
        return self._result("close_followup",
                            f"Closed and verified: follow up with {item['who']}.", verified)

    # ---------- approvals ----------
    def _list_approvals(self) -> dict:
        pending = [a for a in self.store.state["approvals"] if a["status"] == "pending"]
        if not pending:
            return self._result("list_approvals", "Approval inbox is empty. Nothing waits on you.")
        lines = ["Approval inbox:"]
        for a in pending:
            snoozed = f" (snoozed until {a['snoozed_until']})" if a.get("snoozed_until") else ""
            lines.append(f"- {a['id']} [{a['risk']} risk] {a['action']}{snoozed}")
            lines.append(f"  Consequence: {a['consequence']}")
            lines.append(f"  Expires: {a['expires_at']}")
        lines.append("Reply approve, edit, reject, or snooze with the id.")
        return self._result("list_approvals", "\n".join(lines))

    def _decide(self, verb: str, ref: str) -> dict:
        item = self._find_approval(ref)
        if item is None:
            return self._result(verb, f"No pending approval matches {ref}. Nothing changed.", False)
        if verb == "approve":
            item["status"] = "approved"
            if re.search(r"\bclear all memory\b", item["action"], re.I):
                self.store.state["preferences"] = {}
                self.store.state["notes"] = []
                note = "Approved and done. All stored memory was cleared."
            else:
                note = ("Approved. AstraDesk records your yes here; carrying the action out "
                        "in the outside service stays a deliberate next step, never a silent one.")
        elif verb == "reject":
            item["status"] = "rejected"
            note = "Rejected. It will not happen."
        else:
            item["snoozed_until"] = _stamp(_now() + timedelta(hours=24))
            item["expires_at"] = _stamp(_now() + timedelta(hours=24 + APPROVAL_TTL_HOURS))
            note = f"Snoozed for 24 hours. It returns to your inbox after {item['snoozed_until']}."
        self.store.save()
        expected = item["status"]
        verified = self.store.verify(
            lambda s: any(a["id"] == item["id"] and a["status"] == expected
                          for a in s["approvals"]))
        return self._result(verb, f"{note}\nApproval {item['id']}: {item['action']}", verified)

    def _edit_approval(self, ref: str, new_action: str) -> dict:
        item = self._find_approval(ref)
        if item is None:
            return self._result("edit_approval",
                                f"No pending approval matches {ref}. Nothing changed.", False)
        item["action"] = new_action
        self.store.save()
        verified = self.store.verify(
            lambda s: any(a["id"] == item["id"] and a["action"] == new_action
                          for a in s["approvals"]))
        return self._result("edit_approval",
                            f"Edited and verified. Approval {item['id']} now reads: {new_action}",
                            verified)

    # ---------- briefing, calculation, research ----------
    def _briefing(self) -> dict:
        today = _now().strftime("%A %Y-%m-%d")
        open_tasks = [t for t in self.store.state["tasks"] if not t["done"]]
        due = self.due_reminders()
        upcoming = [r for r in self._active_reminders() if r not in due]
        followups = self._open_followups()
        pending = [a for a in self.store.state["approvals"] if a["status"] == "pending"]
        lines = [f"Daily briefing for {today} ({self.mode}):"]
        lines.append(f"Tasks: {len(open_tasks)} open"
                     + (": " + "; ".join(t["title"] for t in open_tasks[:5]) if open_tasks else "."))
        lines.append(f"Reminders due now: {len(due)}"
                     + (": " + "; ".join(r["title"] for r in due) if due else "."))
        lines.append(f"Upcoming reminders: {len(upcoming)}.")
        lines.append(f"Open follow ups: {len(followups)}"
                     + (": " + "; ".join(f["who"] for f in followups[:5]) if followups else "."))
        lines.append(f"Approvals waiting on you: {len(pending)}.")
        prefs = self.store.state["preferences"]
        if prefs:
            lines.append("Remembered for you: " +
                         "; ".join(f"{k} is {v}" for k, v in sorted(prefs.items())))
        return self._result("briefing", "\n".join(lines))

    def _calculate(self, expression: str) -> dict:
        try:
            value = safe_calculate(expression)
        except Exception:
            return self._result("calculate",
                                f"I could not calculate {expression} safely. Nothing guessed.",
                                False)
        shown = int(value) if float(value).is_integer() else round(value, 6)
        return self._result("calculate", f"{expression} = {shown}")

    def _summarize_file(self, path_text: str) -> dict:
        path = Path(path_text).expanduser()
        if not path.is_file():
            return self._result("summarize_file",
                                f"No file exists at {path}. I will not invent its contents.",
                                False)
        text = path.read_text(encoding="utf-8", errors="replace")
        picks = extractive_summary(text)
        if not picks:
            return self._result("summarize_file", f"{path} is empty. Nothing to summarize.", False)
        lines = [f"Summary of {path} (real lines only, cited):"]
        lines += [f"- (line {n}) {sentence}" for n, sentence in picks]
        lines.append(f"Source: {path}")
        return self._result("summarize_file", "\n".join(lines))

    def _research_url(self, url: str) -> dict:
        try:
            if self.fetcher is not None:
                raw = self.fetcher(url)
            else:
                request = urllib.request.Request(
                    url, headers={"User-Agent": "AstraDesk-Agent/1.0"})
                with urllib.request.urlopen(request, timeout=20) as response:
                    raw = response.read(400_000).decode("utf-8", errors="replace")
        except Exception as error:
            return self._result("research_url",
                                f"I could not read {url} ({type(error).__name__}). "
                                "No summary invented.", False)
        title_match = re.search(r"<title[^>]*>(.*?)</title>", raw, re.I | re.S)
        title = html.unescape(re.sub(r"\s+", " ", title_match.group(1)).strip()) \
            if title_match else url
        body = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw, flags=re.I | re.S)
        body = re.sub(r"<[^>]+>", "\n", body)
        body = html.unescape(body)
        picks = extractive_summary(body)
        if not picks:
            return self._result("research_url",
                                f"{url} returned no readable text. No summary invented.", False)
        lines = [f"Research summary: {title}"]
        lines += [f"- {sentence}" for _, sentence in picks]
        lines.append(f"Source: {url}")
        return self._result("research_url", "\n".join(lines))

    def _answer(self, command: str) -> dict:
        if self.gemini.live:
            prefs = json.dumps(self.store.state["preferences"])
            prompt = (f"You are {APP_NAME}, a personal assistant built by {AUTHOR}. "
                      f"Known user preferences: {prefs}. Answer in plain words, "
                      f"never invent facts, say when unsure.\n\nUser: {command}")
            text = self.gemini.ask(prompt)
            if text:
                return self._result("answer", text.strip())
            return self._result(
                "answer",
                "Gemini could not be reached, so I am answering in offline demo mode: "
                "I can run every local tool (memory, tasks, reminders, approvals, "
                "follow ups, briefing, calculation, file and web summaries). "
                "Say help for examples.", False)
        return self._result(
            "answer",
            "Offline demo mode: no GEMINI_API_KEY is set, so general questions wait "
            "for Gemini, while every local tool works right now. Try: briefing, "
            "add task ..., remind me to ..., remember my city is ..., or help.")


HELP_TEXT = """I am AstraDesk, your desktop personal assistant. Plain words work:
- remember my city is Glassboro / what do you remember / forget city
- add task finish the report / list tasks / done task 1
- remind me to call Sam tomorrow at 10am / every day at 9am drink water
- list reminders / cancel reminder 1
- follow up with Sam about the invoice / list follow ups / close follow up 1
- briefing
- calculate 128 * 46
- summarize file notes.txt / research https://example.com
- approvals (risky actions wait here for your yes; approve, edit, reject, snooze)
- clear all memory (asks for approval first, like every risky action)
Set GEMINI_API_KEY in your environment for live Gemini answers. Without it I run
in clearly labelled offline demo mode and every local tool still works."""


# ---------- voice, where the platform allows ----------
def speak(text: str) -> dict:
    """Voice output through the platform speech engine, typed fallback noted."""
    system = sys.platform
    try:
        if system == "darwin" and shutil.which("say"):
            subprocess.run(["say", text], timeout=60, check=False)
            return {"spoken": True, "engine": "macOS say"}
        if system.startswith("win"):
            script = ("Add-Type -AssemblyName System.Speech; "
                      "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                      f"$s.Speak('{text.replace(chr(39), chr(39) * 2)}')")
            subprocess.run(["powershell", "-Command", script], timeout=60, check=False)
            return {"spoken": True, "engine": "Windows SpeechSynthesizer"}
        for engine in ("espeak-ng", "espeak", "spd-say"):
            if shutil.which(engine):
                subprocess.run([engine, text], timeout=60, check=False)
                return {"spoken": True, "engine": engine}
    except Exception:
        pass
    return {"spoken": False,
            "engine": "none found",
            "fallback": "Typed output shown instead. Install a speech engine or use the web app voice."}


def listen() -> dict:
    """Voice input when an optional recognizer is installed, typed fallback else."""
    try:
        import speech_recognition  # optional, never required
    except ImportError:
        return {"heard": None,
                "fallback": "Voice input needs the optional SpeechRecognition package and a "
                            "microphone. Typed input works everywhere, and the web app uses "
                            "your browser voice where available."}
    recognizer = speech_recognition.Recognizer()
    try:
        with speech_recognition.Microphone() as source:
            audio = recognizer.listen(source, timeout=8)
        return {"heard": recognizer.recognize_google(audio), "fallback": None}
    except Exception as error:
        return {"heard": None, "fallback": f"Could not hear that ({type(error).__name__}). Type it instead."}
