#!/usr/bin/env python3
"""Print your Telegram chat ID. First send any message to your bot, then run:

    python get_chat_id.py <BOT_TOKEN>
"""
import json
import sys
import urllib.request

if len(sys.argv) != 2:
    sys.exit("Usage: python get_chat_id.py <BOT_TOKEN>")

url = f"https://api.telegram.org/bot{sys.argv[1]}/getUpdates"
with urllib.request.urlopen(url, timeout=30) as resp:
    data = json.load(resp)

chats = {}
for update in data.get("result", []):
    msg = update.get("message") or update.get("edited_message")
    if msg:
        chat = msg["chat"]
        chats[chat["id"]] = chat.get("first_name") or chat.get("title") or ""

if not chats:
    print("No messages found. Send 'hi' to your bot in Telegram, then run this again.")
for chat_id, name in chats.items():
    print(f"Chat ID: {chat_id}   ({name})")
