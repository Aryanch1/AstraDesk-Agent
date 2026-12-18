"""AstraDesk Agent desktop window (Tkinter, standard library).

Author: Aryanmouli Cherupalli. This is the file PyInstaller turns into the
Windows exe. Type plain language commands, or tap a quick action. Voice
output uses the platform speech engine where available, with typed
fallback. State lives in ~/.astradesk/state.json.
"""

import tkinter as tk
from tkinter import scrolledtext

from agent import APP_NAME, AstraDesk, listen, speak

BG = "#0b1020"
PANEL = "#151b31"
TEXT = "#eef1ff"
MUTED = "#9aa6c7"
ACCENT = "#6ee7c8"


class AstraDeskWindow:
    def __init__(self, root: tk.Tk):
        self.agent = AstraDesk()
        root.title(APP_NAME)
        root.geometry("860x640")
        root.configure(bg=BG)

        header = tk.Label(root, text="AstraDesk", font=("Segoe UI", 26, "bold"),
                          bg=BG, fg=TEXT)
        header.pack(anchor="w", padx=20, pady=(16, 0))
        self.status = tk.Label(root, text=f"Mode: {self.agent.mode}",
                               font=("Segoe UI", 10), bg=BG, fg=MUTED)
        self.status.pack(anchor="w", padx=20, pady=(0, 10))

        self.transcript = scrolledtext.ScrolledText(
            root, wrap="word", bg=PANEL, fg=TEXT, font=("Segoe UI", 11),
            borderwidth=0, padx=14, pady=12)
        self.transcript.pack(fill="both", expand=True, padx=20)
        self._say("AstraDesk",
                  "I am ready. Ask in plain words: briefing, add task ..., "
                  "remind me to ..., remember my city is ..., approvals, help.")

        quick = tk.Frame(root, bg=BG)
        quick.pack(fill="x", padx=20, pady=10)
        for label, command in [("Briefing", "briefing"), ("Tasks", "list tasks"),
                               ("Reminders", "list reminders"),
                               ("Approvals", "approvals"),
                               ("Follow ups", "list follow ups"),
                               ("Memory", "what do you remember"),
                               ("Help", "help")]:
            tk.Button(quick, text=label, command=lambda c=command: self._run(c),
                      bg=PANEL, fg=TEXT, activebackground=ACCENT,
                      relief="flat", padx=10, pady=6).pack(side="left", padx=3)

        row = tk.Frame(root, bg=BG)
        row.pack(fill="x", padx=20, pady=(0, 18))
        self.entry = tk.Entry(row, font=("Segoe UI", 12), bg=PANEL, fg=TEXT,
                              insertbackground=TEXT, relief="flat")
        self.entry.pack(side="left", fill="x", expand=True, ipady=9, padx=(0, 8))
        self.entry.bind("<Return>", lambda _event: self._submit())
        self.entry.focus_set()
        tk.Button(row, text="Ask", command=self._submit, bg=ACCENT, fg="#06231b",
                  relief="flat", padx=18, pady=8,
                  font=("Segoe UI", 11, "bold")).pack(side="left", padx=3)
        tk.Button(row, text="Speak reply", command=self._speak_last, bg=PANEL,
                  fg=TEXT, relief="flat", padx=12, pady=8).pack(side="left", padx=3)
        tk.Button(row, text="Voice input", command=self._voice_input, bg=PANEL,
                  fg=TEXT, relief="flat", padx=12, pady=8).pack(side="left", padx=3)
        self.last_reply = ""

    def _say(self, who: str, text: str) -> None:
        self.transcript.insert("end", f"{who}: {text}\n\n")
        self.transcript.see("end")

    def _run(self, command: str) -> None:
        result = self.agent.handle(command)
        self.last_reply = result["reply"]
        verified = "verified against stored state" if result["verified"] else "not verified"
        self._say("You", command)
        self._say("AstraDesk", f"{result['reply']}\n[{result['tool']} · {verified} · {result['mode']}]")
        self.status.config(text=f"Mode: {result['mode']}")

    def _submit(self) -> None:
        command = self.entry.get().strip()
        if command:
            self.entry.delete(0, "end")
            self._run(command)

    def _speak_last(self) -> None:
        if self.last_reply:
            outcome = speak(self.last_reply)
            if not outcome["spoken"]:
                self._say("AstraDesk", outcome["fallback"])

    def _voice_input(self) -> None:
        heard = listen()
        if heard["heard"]:
            self._run(heard["heard"])
        else:
            self._say("AstraDesk", heard["fallback"])


def main() -> None:
    root = tk.Tk()
    AstraDeskWindow(root)
    root.mainloop()


if __name__ == "__main__":
    main()
