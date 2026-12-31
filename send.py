#!/usr/bin/env python3
"""Kannada phrase bot: morning lessons and evening quizzes on Telegram.

Usage:
    python send.py morning            # send today's new phrases
    python send.py evening            # send quiz polls (today + all earlier lessons)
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
EXPLANATION_LIMIT = 195  # Telegram allows 200; emojis can count as 2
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


def lesson_day(config, today):
    """0-based lesson day. `resume` restarts the count after a gap in lessons."""
    day = (today - date.fromisoformat(config["start_date"])).days
    resume = config.get("resume")
    if resume:
        first = resume["lesson_day"] - 1
        since = (today - date.fromisoformat(resume["date"])).days
        day = first + since if since >= 0 else min(day, first - 1)
    return day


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
        for attempt in range(4):
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    json.load(resp)
                break
            except urllib.error.HTTPError as e:
                body = e.read().decode("utf-8", "replace")
                if e.code == 429 and attempt < 3:  # rate limited: wait as told
                    try:
                        wait = json.loads(body)["parameters"]["retry_after"]
                    except (ValueError, KeyError):
                        wait = 5
                    time.sleep(wait + 1)
                    continue
                sys.exit(f"Telegram {method} failed: {e.code} {body}")
        time.sleep(1.1)  # Telegram allows about 1 message/second per chat

    def message(self, text):
        self.call("sendMessage", {"text": text, "parse_mode": "HTML"})

    def quiz(self, question, options, correct, explanation):
        self.call("sendPoll", {
            "question": question[:300],
            "options": [{"text": o[:100]} for o in options],
            "type": "quiz",
            "correct_option_id": correct,
            "explanation": explanation[:EXPLANATION_LIMIT],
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

def explain(p):
    """Shown by Telegram when you answer: meaning, then word by word, then the tip."""
    text = f"{p['roman']} = {p['english']}"
    words = ""
    for w, m in p["words"]:
        piece = (" · " if words else "\n📖 ") + f"{w} = {m}"
        if len(text) + len(words) + len(piece) > EXPLANATION_LIMIT:
            break
        words += piece
    text += words
    tip = f"\n💡 {p['tip']}"
    return text + tip if len(text) + len(tip) <= EXPLANATION_LIMIT else text


def make_quiz(p, learned, rng, to_english):
    """Wrong options also come from phrases already learned."""
    field, other = ("english", "roman") if to_english else ("roman", "english")
    answer = p[field]
    same_cat = [q for q in learned if q["category"] == p["category"]]
    others = [q for q in learned if q["category"] != p["category"]]
    rng.shuffle(same_cat)
    rng.shuffle(others)
    distractors = []
    for q in same_cat + others:
        if q[field] != answer and q[other] != p[other] and q[field] not in distractors:
            distractors.append(q[field])
        if len(distractors) == 3:
            break
    options = distractors + [answer]
    rng.shuffle(options)
    if to_english:
        question = f"What does “{p['roman']}” ({p['kannada']}) mean?"
    else:
        question = f"How do you say “{p['english']}” in Kannada?"
    return question, options, options.index(answer), explain(p)


def pick_quiz(config, total, day):
    """Phrase indexes for the quiz on `day`, and how many of them are new today.

    Today's phrases come first, then one phrase from each of review_days_ago,
    then whichever learned phrases have gone longest without being asked, so
    every completed lesson keeps coming back. Nothing is stored: the earlier
    quizzes are replayed from day 0 to know what was asked when.
    """
    per_day, size = config["phrases_per_day"], config["quiz_size"]
    last_asked = {}
    picks, new = [], 0
    for d in range(day + 1):
        rng = random.Random(d)
        learned = range(min((d + 1) * per_day, total))
        picks = list(phrases_for_day(range(total), d, per_day))
        new = len(picks)
        for ago in config["review_days_ago"]:
            past = phrases_for_day(range(total), d - ago, per_day)
            if past:
                picks.append(rng.choice(past))
        rest = [i for i in learned if i not in picks]
        rng.shuffle(rest)  # random order among equally old phrases
        rest.sort(key=lambda i: last_asked.get(i, -1))
        picks = (picks + rest)[:size]
        for i in picks:
            last_asked[i] = d
    return picks, new


def evening(tg, config, phrases, day, today):
    if day < 0:
        tg.message(f"⏳ Lessons start on {config['start_date']}. See you then!")
        return
    rng = random.Random(today.isoformat())  # same date -> same quiz
    learned = phrases[:(day + 1) * config["phrases_per_day"]]
    picks, new = pick_quiz(config, len(phrases), day)

    tg.message(
        f"🌙 <b>Evening quiz · {len(picks)} questions</b>\n"
        f"{new} from the latest lesson + {len(picks) - new} from all your earlier lessons\n"
        "Answer each one, then say the Kannada phrase out loud 🔊"
    )
    for n, i in enumerate(picks):
        q, opts, correct, expl = make_quiz(phrases[i], learned, rng, to_english=(n % 2 == 0))
        tg.quiz(q, opts, correct, expl)
    tg.message(
        "🎙 <b>Speaking practice</b>\n"
        "Tap the box to copy it, paste it into Claude or ChatGPT, "
        "then switch to voice mode and reply out loud.\n\n"
        f"<pre>{escape(rehearsal_prompt([phrases[i] for i in picks], day), quote=False)}</pre>"
    )
    tg.message("✅ Done for today! Try using one of these phrases with someone tomorrow.")


# Role-play scene for the latest lesson's category: (situation, who the AI plays)
SCENES = {
    "Greetings": ("meeting a new neighbour in the lift", "the neighbour"),
    "Introductions": ("getting to know a new colleague over tea", "the colleague"),
    "Understanding": ("asking a local to explain words I don't understand", "the local"),
    "Numbers & Money": ("buying things at a small shop and paying", "the shopkeeper"),
    "Auto & Travel": ("taking an auto rickshaw across Bengaluru", "the auto driver"),
    "Directions": ("being lost and asking for the way", "a passer-by"),
    "Shopping": ("bargaining at a street market", "the vendor"),
    "Food": ("ordering at a darshini (small cafe)", "the waiter"),
    "Office": ("a normal day at the office", "my colleague"),
    "Time": ("making plans to meet a friend", "my friend"),
    "Health & Feelings": ("telling a friend I'm not feeling well", "my friend"),
    "Social & Help": ("chatting with a friendly neighbour", "the neighbour"),
    "Daily Routine": ("a neighbour asking about my daily routine", "the neighbour"),
    "Family & People": ("talking about our families with a neighbour aunty", "the neighbour aunty"),
    "Home & Neighbours": ("sorting out problems at home with the building caretaker", "the caretaker"),
    "Phone & Deliveries": ("a delivery person calling me to find my flat", "the delivery person"),
    "Market & Cooking": ("buying vegetables and talking about cooking", "the vegetable vendor"),
    "Eating Out": ("eating at a busy Bengaluru restaurant", "the waiter"),
    "Weather & Nature": ("small talk about the weather at the bus stop", "a stranger"),
    "Colours & Descriptions": ("shopping for a shirt in a clothes shop", "the shop assistant"),
    "Numbers & Dates": ("fixing a date and time for an appointment", "the receptionist"),
    "Talking About the Past": ("telling a friend what I did last weekend", "my friend"),
    "Plans & Future": ("planning a weekend trip with a friend", "my friend"),
    "Can, Must & May": ("asking permission and rules at a new office", "the office manager"),
    "Office Talk": ("a work meeting about a delayed task", "my manager"),
    "Bus, Metro & Traffic": ("travelling by BMTC bus and metro", "the conductor"),
    "Doctor & Health": ("visiting a doctor at a clinic", "the doctor"),
    "Rent, Bank & Services": ("looking at a flat to rent", "the house owner"),
    "Opinions & Feelings": ("sharing opinions about life in Bengaluru", "my friend"),
    "Joining Sentences": ("explaining why I was late and what I'll do next", "my friend"),
    "Festivals & Culture": ("visiting a friend's home during a festival", "my friend's mother"),
    "Slang & Small Talk": ("hanging out with a close local friend", "my close friend"),
    "Real Conversations": ("a long chat with a new Kannadiga friend", "the new friend"),
}


def rehearsal_prompt(items, day):
    """Prompt to paste into an AI voice assistant to rehearse the quiz phrases."""
    scene, role = SCENES.get(items[0]["category"], ("everyday chat in Bengaluru", "a friendly local"))
    lines = "\n".join(
        f"{n}. {p['english']} = {p['roman']} ({p['kannada']})" for n, p in enumerate(items, 1)
    )
    return (
        f"You are my Kannada speaking partner. I'm learning spoken Bengaluru Kannada "
        f"and I'm on lesson day {day + 1}.\n\n"
        f"Role-play: {scene}. You play {role}, I play myself.\n\n"
        "Rules:\n"
        "- Speak simple, colloquial Bengaluru Kannada, slowly. "
        "One short sentence at a time, then wait for my reply.\n"
        "- Use the phrases below as much as you can, and steer the conversation "
        "so I need to use them too.\n"
        "- If I make a mistake or use English, say the correct Kannada sentence once, "
        "briefly, then carry on.\n"
        "- If I'm stuck, give me a short hint in English.\n"
        "- After about 10 exchanges, stop the role-play. Say each English meaning below "
        "one at a time and let me answer in Kannada. Correct me, and at the end tell me "
        "which ones to practise again.\n\n"
        f"Today's phrases:\n{lines}\n\n"
        "Start the role-play now with your first line in Kannada."
    )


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
    day = lesson_day(config, today)

    tg = Telegram(args.dry_run)
    if args.mode == "morning":
        morning(tg, config, phrases, day)
    else:
        evening(tg, config, phrases, day, today)


if __name__ == "__main__":
    main()
