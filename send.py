#!/usr/bin/env python3
"""Kannada phrase bot: morning lessons and evening quizzes on Telegram.

Usage:
    python send.py morning            # send today's new phrases
    python send.py evening            # send quiz polls (today + spaced review)
    python send.py morning --dry-run  # print instead of sending
    python send.py evening --dry-run --date 2026-11-27

Needs env vars TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID (not for --dry-run).
Progress is derived from start_date in config.json, so no state is stored.
"""
import argparse
import json
import os
import random
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent
IST = timezone(timedelta(hours=5, minutes=30))
LEGEND = "ā ī ū ē ō = stretch the vowel · T D N L = curl tongue back"


def load_dotenv():
    """For local runs: read KEY=value lines from .env (never committed)."""
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            key, sep, value = line.partition("=")
            if sep and value.strip() and not key.startswith("#"):
                os.environ.setdefault(key.strip(), value.strip())


def load():
    config = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    phrases = json.loads((ROOT / "phrases.json").read_text(encoding="utf-8"))
    return config, phrases


def phrases_for_day(phrases, day, per_day):
    """Phrases introduced on lesson day `day` (0-based)."""
    if day < 0:
        return []
    return phrases[day * per_day:(day + 1) * per_day]


# ---------- Telegram ----------

class Telegram:
    def __init__(self, dry_run):
        self.dry_run = dry_run
        if not dry_run:
            self.token = os.environ.get("TELEGRAM_BOT_TOKEN")
            self.chat_id = os.environ.get("TELEGRAM_CHAT_ID")
            if not self.token or not self.chat_id:
                sys.exit("Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID.")

    def call(self, method, payload):
        if self.dry_run:
            print(f"\n----- {method} -----")
            if method == "sendMessage":
                print(payload["text"])
            else:
                print("Q:", payload["question"])
                for i, opt in enumerate(payload["options"]):
                    mark = "  <-- correct" if i == payload["correct_option_id"] else ""
                    print(f"   {i + 1}. {opt['text']}{mark}")
                print("   (explanation)", payload["explanation"])
            return
        payload = {"chat_id": self.chat_id, **payload}
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{self.token}/{method}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                json.load(resp)
        except urllib.error.HTTPError as e:
            sys.exit(f"Telegram {method} failed: {e.code} {e.read().decode('utf-8', 'replace')}")
        time.sleep(0.5)  # stay well under Telegram rate limits

    def message(self, text):
        self.call("sendMessage", {"text": text, "parse_mode": "HTML"})

    def quiz(self, question, options, correct, explanation):
        self.call("sendPoll", {
            "question": question[:300],
            "options": [{"text": o[:100]} for o in options],
            "type": "quiz",
            "correct_option_id": correct,
            "explanation": explanation[:200],
            "is_anonymous": False,
        })


# ---------- Morning ----------

def format_phrase(i, p):
    words = " · ".join(f"<i>{escape(w, quote=False)}</i> = {escape(m, quote=False)}" for w, m in p["words"])
    return (
        f"<b>{i}. {escape(p['english'], quote=False)}</b>\n"
        f"🗣 <b>{escape(p['roman'], quote=False)}</b>\n"
        f"✍️ {escape(p['kannada'], quote=False)}\n"
        f"📖 {words}\n"
        f"💡 {escape(p['tip'], quote=False)}"
    )


def morning(tg, config, phrases, day):
    per_day = config["phrases_per_day"]
    todays = phrases_for_day(phrases, day, per_day)
    if day < 0:
        tg.message(f"⏳ Lessons start on {config['start_date']}. See you then!")
        return
    if not todays:
        tg.message(
            f"🎉 You've covered all {len(phrases)} phrases!\n"
            "Ask for the next batch to add to phrases.json. "
            "Evening review quizzes will keep running meanwhile."
        )
        return
    total_days = -(-len(phrases) // per_day)
    header = f"🌅 <b>Day {day + 1} of {total_days} · {escape(todays[0]['category'], quote=False)}</b>\nSay each one out loud 3 times 🔊"
    body = "\n\n".join(format_phrase(i + 1, p) for i, p in enumerate(todays))
    tg.message(f"{header}\n\n{body}\n\n<i>{LEGEND}</i>")


# ---------- Evening ----------

def make_quiz(p, all_phrases, rng, to_english):
    field = "english" if to_english else "roman"
    answer = p[field]
    same_cat = [q for q in all_phrases if q["category"] == p["category"]]
    others = [q for q in all_phrases if q["category"] != p["category"]]
    rng.shuffle(same_cat)
    rng.shuffle(others)
    distractors = []
    for q in same_cat + others:
        if q[field] != answer and q[field] not in distractors:
            distractors.append(q[field])
        if len(distractors) == 3:
            break
    options = distractors + [answer]
    rng.shuffle(options)
    if to_english:
        question = f"What does “{p['roman']}” ({p['kannada']}) mean?"
    else:
        question = f"How do you say “{p['english']}” in Kannada?"
    explanation = f"{p['roman']} = {p['english']}. {p['tip']}"
    return question, options, options.index(answer), explanation


def evening(tg, config, phrases, day, today):
    per_day = config["phrases_per_day"]
    if day < 0:
        tg.message(f"⏳ Lessons start on {config['start_date']}. See you then!")
        return
    rng = random.Random(today.isoformat())  # same date -> same quiz

    learned = phrases[:min((day + 1) * per_day, len(phrases))]
    todays = phrases_for_day(phrases, day, per_day)
    if not todays:  # bank finished: review random learned phrases
        todays = rng.sample(learned, min(per_day, len(learned)))

    review = []
    for ago in config["review_days_ago"]:
        past = phrases_for_day(phrases, day - ago, per_day)
        if past:
            review.append(rng.choice(past))

    items = [(p, "today") for p in todays] + [(p, "review") for p in review]
    tg.message(
        f"🌙 <b>Evening quiz · {len(todays)} from today + {len(review)} review</b>\n"
        "Answer each one, then say the Kannada phrase out loud 🔊"
    )
    for n, (p, _) in enumerate(items):
        q, opts, correct, expl = make_quiz(p, phrases, rng, to_english=(n % 2 == 0))
        tg.quiz(q, opts, correct, expl)
    tg.message("✅ Done for today! Try using one of these phrases with someone tomorrow.")


# ---------- Main ----------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["morning", "evening"])
    ap.add_argument("--dry-run", action="store_true", help="print instead of sending")
    ap.add_argument("--date", help="pretend today is YYYY-MM-DD (for testing)")
    args = ap.parse_args()

    load_dotenv()
    config, phrases = load()
    today = date.fromisoformat(args.date) if args.date else datetime.now(IST).date()
    day = (today - date.fromisoformat(config["start_date"])).days

    tg = Telegram(args.dry_run)
    if args.mode == "morning":
        morning(tg, config, phrases, day)
    else:
        evening(tg, config, phrases, day, today)


if __name__ == "__main__":
    main()
