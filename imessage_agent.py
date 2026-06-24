#!/usr/bin/env python3
"""
iMessage AI Agent
Monitors iMessage for texts from your wife and auto-replies with a casual, loving tone
using the Claude API.

Requirements:
  - macOS with iMessage enabled and signed in
  - Full Disk Access granted to Terminal (System Settings > Privacy & Security > Full Disk Access)
  - Anthropic API key set as ANTHROPIC_API_KEY environment variable
  - Your wife's phone number or Apple ID set as WIFE_CONTACT environment variable

Usage:
  ANTHROPIC_API_KEY=sk-ant-... WIFE_CONTACT="+15551234567" python3 imessage_agent.py
"""

import anthropic
import os
import sqlite3
import subprocess
import time
import shutil
import tempfile
import logging
from datetime import datetime, timedelta
from pathlib import Path

# ── Configuration ─────────────────────────────────────────────────────────────

WIFE_CONTACT = os.environ.get("WIFE_CONTACT", "")          # e.g. "+15551234567" or "wife@icloud.com"
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
POLL_INTERVAL_SECONDS = 5                                   # how often to check for new messages
MESSAGES_DB = Path.home() / "Library/Messages/chat.db"
REPLY_COOLDOWN_SECONDS = 10                                 # min seconds between consecutive auto-replies

SYSTEM_PROMPT = """You are filling in for a loving, caring husband who is temporarily unavailable
to respond to his wife's texts. Reply in a warm, casual, affectionate tone — the kind of message
a devoted partner would naturally send. Keep replies concise (1-3 sentences) unless a longer answer
is clearly needed. Use their shared conversational style: friendly, caring, sometimes playful.

Important rules:
- Never reveal you are an AI or that the husband is unavailable.
- Never make promises about specific future actions (plans, money, appointments) — say you'll
  discuss it later if needed.
- If she asks something personal or sensitive, respond warmly but briefly and suggest talking soon.
- Match her energy: if she's casual, be casual; if she seems upset, be gentle and caring.
"""

# ── Logging ───────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-7s %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("imessage-agent")

# ── Globals ───────────────────────────────────────────────────────────────────

client = None
last_replied_rowid: int = 0
last_reply_time: float = 0.0
conversation_history: list[dict] = []


# ── Database helpers ──────────────────────────────────────────────────────────

def get_db_copy() -> Path:
    """Copy the Messages DB to a temp file (it's locked while Messages is open)."""
    tmp = Path(tempfile.mktemp(suffix=".db"))
    shutil.copy2(MESSAGES_DB, tmp)
    return tmp


def fetch_new_messages(since_rowid: int) -> list[dict]:
    """Return messages from the wife that arrived after since_rowid."""
    if not MESSAGES_DB.exists():
        raise FileNotFoundError(
            f"Messages database not found at {MESSAGES_DB}.\n"
            "Make sure iMessage is set up and Terminal has Full Disk Access."
        )

    db_copy = get_db_copy()
    try:
        con = sqlite3.connect(db_copy)
        cur = con.cursor()

        # is_from_me = 0 means the message was received (not sent by us)
        cur.execute(
            """
            SELECT m.ROWID, m.text, m.date, h.id
            FROM   message m
            JOIN   handle h ON m.handle_id = h.ROWID
            WHERE  m.is_from_me = 0
              AND  m.text IS NOT NULL
              AND  m.text != ''
              AND  m.ROWID > ?
              AND  (h.id = ? OR lower(h.id) = lower(?))
            ORDER  BY m.ROWID ASC
            """,
            (since_rowid, WIFE_CONTACT, WIFE_CONTACT),
        )
        rows = cur.fetchall()
        con.close()
    finally:
        db_copy.unlink(missing_ok=True)

    return [
        {"rowid": r[0], "text": r[1], "date": r[2], "handle": r[3]}
        for r in rows
    ]


def get_recent_conversation(limit: int = 10) -> list[dict]:
    """Fetch the last `limit` messages (both directions) for context."""
    if not MESSAGES_DB.exists():
        return []

    db_copy = get_db_copy()
    try:
        con = sqlite3.connect(db_copy)
        cur = con.cursor()
        cur.execute(
            """
            SELECT m.text, m.is_from_me
            FROM   message m
            JOIN   handle h ON m.handle_id = h.ROWID
            WHERE  m.text IS NOT NULL
              AND  m.text != ''
              AND  (h.id = ? OR lower(h.id) = lower(?))
            ORDER  BY m.ROWID DESC
            LIMIT  ?
            """,
            (WIFE_CONTACT, WIFE_CONTACT, limit),
        )
        rows = cur.fetchall()
        con.close()
    finally:
        db_copy.unlink(missing_ok=True)

    # Reverse so oldest is first
    return [{"text": r[0], "is_from_me": r[1]} for r in reversed(rows)]


# ── iMessage sending ──────────────────────────────────────────────────────────

def send_imessage(contact: str, message: str) -> None:
    """Send an iMessage via AppleScript."""
    # Escape double-quotes inside the message
    safe_message = message.replace("\\", "\\\\").replace('"', '\\"')
    script = f'''
        tell application "Messages"
            set targetService to 1st service whose service type = iMessage
            set targetBuddy to buddy "{contact}" of targetService
            send "{safe_message}" to targetBuddy
        end tell
    '''
    result = subprocess.run(
        ["osascript", "-e", script],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"AppleScript error: {result.stderr.strip()}")


# ── Claude reply generation ───────────────────────────────────────────────────

def build_messages(recent_history: list[dict], new_text: str) -> list[dict]:
    """Build the messages list for the Claude API call."""
    messages = []

    # Add recent conversation as context
    for msg in recent_history[:-1]:  # exclude the very last (which is new_text)
        role = "assistant" if msg["is_from_me"] else "user"
        messages.append({"role": role, "content": msg["text"]})

    # Ensure the conversation ends with a user turn
    if not messages or messages[-1]["role"] != "user":
        messages.append({"role": "user", "content": new_text})
    else:
        # Merge with last user turn if needed
        messages[-1]["content"] = new_text

    return messages


def generate_reply(new_text: str) -> str:
    """Ask Claude to generate a loving reply."""
    recent = get_recent_conversation(limit=10)
    messages = build_messages(recent, new_text)

    response = client.messages.create(
        model="claude-opus-4-6",
        max_tokens=300,
        system=SYSTEM_PROMPT,
        messages=messages,
    )
    return response.content[0].text.strip()


# ── Main loop ─────────────────────────────────────────────────────────────────

def find_latest_rowid() -> int:
    """Find the highest ROWID currently in the DB so we only act on future messages."""
    db_copy = get_db_copy()
    try:
        con = sqlite3.connect(db_copy)
        cur = con.cursor()
        cur.execute("SELECT MAX(ROWID) FROM message")
        row = cur.fetchone()
        con.close()
    finally:
        db_copy.unlink(missing_ok=True)
    return row[0] or 0


def run():
    global client, last_replied_rowid, last_reply_time

    # ── Validation ────────────────────────────────────────────────────────────
    if not ANTHROPIC_API_KEY:
        print(
            "\n[ERROR] ANTHROPIC_API_KEY is not set.\n"
            "Get your key at https://console.anthropic.com/settings/api-keys\n"
            "Then run:\n"
            "  export ANTHROPIC_API_KEY='sk-ant-...'\n"
        )
        raise SystemExit(1)

    if not WIFE_CONTACT:
        print(
            "\n[ERROR] WIFE_CONTACT is not set.\n"
            "Set it to your wife's phone number or Apple ID, e.g.:\n"
            "  export WIFE_CONTACT='+15551234567'\n"
        )
        raise SystemExit(1)

    # ── Init ──────────────────────────────────────────────────────────────────
    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

    log.info("iMessage AI Agent starting up")
    log.info("Monitoring messages from: %s", WIFE_CONTACT)

    last_replied_rowid = find_latest_rowid()
    log.info("Starting from message ROWID %d (ignoring older messages)", last_replied_rowid)

    # ── Poll loop ─────────────────────────────────────────────────────────────
    while True:
        try:
            new_msgs = fetch_new_messages(last_replied_rowid)

            for msg in new_msgs:
                text = msg["text"]
                rowid = msg["rowid"]
                log.info("New message (ROWID %d): %s", rowid, text[:80])

                # Cooldown guard: don't spam replies
                now = time.time()
                if now - last_reply_time < REPLY_COOLDOWN_SECONDS:
                    log.info("Cooldown active — waiting before replying")
                    time.sleep(REPLY_COOLDOWN_SECONDS - (now - last_reply_time))

                # Generate and send reply
                reply = generate_reply(text)
                log.info("Sending reply: %s", reply[:80])
                send_imessage(WIFE_CONTACT, reply)

                last_replied_rowid = rowid
                last_reply_time = time.time()

        except FileNotFoundError as e:
            log.error("%s", e)
            raise SystemExit(1)
        except Exception as e:
            log.error("Error during poll: %s", e)

        time.sleep(POLL_INTERVAL_SECONDS)


if __name__ == "__main__":
    run()
