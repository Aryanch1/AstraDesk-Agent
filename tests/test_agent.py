"""Trial tests for AstraDesk Agent. Author: Aryanmouli Cherupalli."""

import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "desktop"))

from agent import AstraDesk, Gemini, Store, safe_calculate, speak, listen  # noqa: E402


def make_agent(tmp_path, monkeypatch=None, gemini=None, fetcher=None):
    if monkeypatch is not None:
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    store = Store(tmp_path / "state.json")
    return AstraDesk(store=store, gemini=gemini or Gemini(), fetcher=fetcher)


def test_memory_persists_view_and_forget(tmp_path, monkeypatch):
    agent = make_agent(tmp_path, monkeypatch)
    result = agent.handle("remember my city is Glassboro")
    assert result["verified"] and "Glassboro" in result["reply"]
    fresh = AstraDesk(store=Store(tmp_path / "state.json"), gemini=Gemini())
    assert "city: Glassboro" in fresh.handle("what do you remember")["reply"]
    assert fresh.handle("forget city")["verified"]
    assert "empty" in fresh.handle("what do you remember")["reply"]


def test_clear_all_memory_needs_approval_then_clears(tmp_path, monkeypatch):
    agent = make_agent(tmp_path, monkeypatch)
    agent.handle("remember my name is Aryan")
    asked = agent.handle("clear all memory")
    assert asked["tool"] == "request_approval" and "high risk" in asked["reply"]
    assert "Aryan" in agent.handle("what do you remember")["reply"]
    approval_id = agent.store.state["approvals"][0]["id"]
    done = agent.handle(f"approve {approval_id}")
    assert done["verified"] and "cleared" in done["reply"]
    assert "empty" in agent.handle("what do you remember")["reply"]


def test_approval_inbox_edit_snooze_reject_and_expiry(tmp_path, monkeypatch):
    agent = make_agent(tmp_path, monkeypatch)
    agent.handle("send email to sam@example.com about the invoice")
    inbox = agent.handle("approvals")["reply"]
    assert "medium risk" in inbox and "Consequence" in inbox
    approval_id = agent.store.state["approvals"][0]["id"]
    edited = agent.handle(f"edit approval {approval_id} to send email to sam@example.com about the revised invoice")
    assert edited["verified"] and "revised" in edited["reply"]
    snoozed = agent.handle(f"snooze {approval_id}")
    assert snoozed["verified"] and "Snoozed" in snoozed["reply"]
    rejected = agent.handle(f"reject {approval_id}")
    assert rejected["verified"] and "will not happen" in rejected["reply"]
    agent.handle("pay the electricity bill")
    stale = agent.store.state["approvals"][-1]
    stale["expires_at"] = (datetime.now().astimezone() - timedelta(hours=1)).isoformat()
    agent.store.save()
    assert "empty" in agent.handle("approvals")["reply"]
    assert agent.store.state["approvals"][-1]["status"] == "expired"


def test_tasks_and_live_verification(tmp_path, monkeypatch):
    agent = make_agent(tmp_path, monkeypatch)
    assert agent.handle("add task finish the report")["verified"]
    assert "1. finish the report" in agent.handle("list tasks")["reply"]
    missing = agent.handle("done task 9")
    assert not missing["verified"] and "Nothing was marked done" in missing["reply"]
    assert agent.handle("done task 1")["verified"]
    assert "No open tasks" in agent.handle("list tasks")["reply"]


def test_reminders_plain_language_recurring_and_cancel(tmp_path, monkeypatch):
    agent = make_agent(tmp_path, monkeypatch)
    once = agent.handle("remind me to call Sam tomorrow at 10am")
    assert once["verified"] and "call Sam" in once["reply"]
    daily = agent.handle("every day at 9am drink water")
    assert daily["verified"] and "repeating daily" in daily["reply"]
    listing = agent.handle("list reminders")["reply"]
    assert "call Sam" in listing and "drink water" in listing
    assert agent.handle("cancel reminder 1")["verified"]
    assert "call Sam" not in agent.handle("list reminders")["reply"]


def test_followups_tracked_until_closed(tmp_path, monkeypatch):
    agent = make_agent(tmp_path, monkeypatch)
    assert agent.handle("follow up with Sam about the invoice")["verified"]
    assert "Sam about the invoice" in agent.handle("list follow ups")["reply"]
    assert "Sam" in agent.handle("briefing")["reply"]
    assert agent.handle("close follow up 1")["verified"]
    assert "No open follow ups" in agent.handle("list follow ups")["reply"]


def test_briefing_covers_tasks_reminders_followups_approvals(tmp_path, monkeypatch):
    agent = make_agent(tmp_path, monkeypatch)
    agent.handle("add task ship the agent")
    agent.handle("remind me to stretch tomorrow at 8am")
    agent.handle("follow up with Priya about the demo")
    agent.handle("send email to priya@example.com about the demo")
    briefing = agent.handle("briefing")["reply"]
    for needle in ["ship the agent", "Upcoming reminders: 1", "Priya",
                   "Approvals waiting on you: 1", "offline demo mode"]:
        assert needle in briefing


def test_calculation_safe_and_exact(tmp_path, monkeypatch):
    agent = make_agent(tmp_path, monkeypatch)
    assert "5888" in agent.handle("calculate 128 * 46")["reply"]
    assert safe_calculate("(3 + 4) * 5") == 35
    try:
        safe_calculate("__import__('os').system('echo hi')")
        raise AssertionError("unsafe expression was allowed")
    except Exception:
        pass


def test_file_summary_cites_real_lines_and_missing_file_is_honest(tmp_path, monkeypatch):
    agent = make_agent(tmp_path, monkeypatch)
    note = tmp_path / "notes.txt"
    note.write_text(
        "The launch moved to Friday because the payment review needs one more day.\n"
        "Short line.\n"
        "Customers asked for clearer invoices and faster refunds this quarter.\n",
        encoding="utf-8")
    summary = agent.handle(f"summarize file {note}")["reply"]
    assert "(line 1)" in summary and "Source:" in summary
    missing = agent.handle(f"summarize file {tmp_path}/nope.txt")
    assert not missing["verified"] and "will not invent" in missing["reply"]


def test_web_research_cites_source(tmp_path, monkeypatch):
    html = ("<html><head><title>Example Research</title></head><body>"
            "<p>Solar storage costs fell sharply this year for home batteries.</p>"
            "<p>Installers reported shorter wait times across three states.</p>"
            "</body></html>")
    agent = make_agent(tmp_path, monkeypatch, fetcher=lambda url: html)
    result = agent.handle("research https://example.com/story")
    assert "Example Research" in result["reply"]
    assert "Source: https://example.com/story" in result["reply"]


def test_offline_demo_labelled_and_gemini_governs_when_key_present(tmp_path, monkeypatch):
    agent = make_agent(tmp_path, monkeypatch)
    answer = agent.handle("why is the sky blue")
    assert "Offline demo mode" in answer["reply"]
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-not-real")
    gemini = Gemini(transport=lambda prompt: "Because air scatters blue light most.")
    live = AstraDesk(store=Store(tmp_path / "live.json"), gemini=gemini)
    assert "Gemini governing" in live.mode
    assert "scatters blue light" in live.handle("why is the sky blue")["reply"]


def test_gemini_failure_falls_back_honestly(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-not-real")
    gemini = Gemini(transport=lambda prompt: None)
    agent = AstraDesk(store=Store(tmp_path / "s.json"), gemini=gemini)
    result = agent.handle("tell me a story")
    assert not result["verified"] and "offline demo mode" in result["reply"]


def test_voice_fallbacks_are_plain():
    outcome = speak("AstraDesk voice check")
    assert "spoken" in outcome
    if not outcome["spoken"]:
        assert "Typed output" in outcome["fallback"]
    heard = listen()
    assert "heard" in heard and "fallback" in heard


def test_help_lists_real_commands(tmp_path, monkeypatch):
    agent = make_agent(tmp_path, monkeypatch)
    help_text = agent.handle("help")["reply"]
    for needle in ["remember my city", "approvals", "briefing", "GEMINI_API_KEY"]:
        assert needle in help_text
