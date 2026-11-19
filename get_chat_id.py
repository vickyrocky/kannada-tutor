#!/usr/bin/env python3
"""Find your Telegram chat ID and save it to .env.

First send any message to your bot, then run:

    python get_chat_id.py              # uses TELEGRAM_BOT_TOKEN from .env
    python get_chat_id.py <BOT_TOKEN>
"""
import json
import os
import sys
import urllib.request
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parent / ".env"


def read_env():
    env = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            key, sep, value = line.partition("=")
            if sep:
                env[key.strip()] = value.strip()
    return env


env = read_env()
token = sys.argv[1] if len(sys.argv) > 1 else env.get("TELEGRAM_BOT_TOKEN") or os.environ.get("TELEGRAM_BOT_TOKEN")
if not token:
    sys.exit("No token. Usage: python get_chat_id.py <BOT_TOKEN>  (or put TELEGRAM_BOT_TOKEN in .env)")

url = f"https://api.telegram.org/bot{token}/getUpdates"
with urllib.request.urlopen(url, timeout=30) as resp:
    data = json.load(resp)

chats = {}
for update in data.get("result", []):
    msg = update.get("message") or update.get("edited_message")
    if msg:
        chat = msg["chat"]
        chats[chat["id"]] = chat.get("first_name") or chat.get("title") or ""

if not chats:
    sys.exit("No messages found. Send 'hi' to your bot in Telegram, then run this again.")

for chat_id, name in chats.items():
    print(f"Chat ID: {chat_id}   ({name})")

if len(chats) == 1:
    env["TELEGRAM_BOT_TOKEN"] = token
    env["TELEGRAM_CHAT_ID"] = str(next(iter(chats)))
    ENV_FILE.write_text("".join(f"{k}={v}\n" for k, v in env.items()), encoding="utf-8")
    print("Saved to .env")
