# Kannada Daily Phrases Bot (free)

Sends you **5 new spoken-Kannada phrases every morning** on Telegram, and an
**evening quiz of 15 questions** (today's 5 + 10 from all earlier lessons). After you
answer, Telegram shows the phrase's meaning, word by word.
Then it sends a speaking-practice prompt with those 15 phrases to paste into Claude or
ChatGPT voice mode for a role-play.

- `phrases.json` – 450 everyday phrases (90 days), each with English, Kannada script,
  transliteration, word-by-word meaning and a usage tip
- `send.py` – sends the morning lesson or evening quiz
- `config.json` – start date, phrases per day, quiz size, review schedule
- `.github/workflows/kannada.yml` – GitHub Action that runs `send.py`
- cron-job.org triggers the Action at your chosen times (free, punctual)

**Transliteration key:** ā ī ū ē ō = long (stretched) vowel · capital T D N L =
tongue curled back (retroflex) · `___` = fill in a place or name.

---

## Setup (one time, ~20 minutes)

### 1. Create the Telegram bot
1. In Telegram, open **@BotFather** → send `/newbot` → pick a name → copy the **bot token**.
2. Open your new bot and send it `hi`.
3. On your PC, in this folder:
   ```
   python get_chat_id.py <BOT_TOKEN>
   ```
   Copy the **Chat ID** it prints.

### 2. Put the code on GitHub
1. Create a new **private** repository on github.com named `kannada-tutor`, no README.
2. In this folder:
   ```
   git init
   git add .
   git commit -m "Kannada phrase bot"
   git branch -M main
   git remote add origin https://github.com/vickyrocky/kannada-tutor.git
   git push -u origin main
   ```
3. Repo → **Settings → Secrets and variables → Actions → New repository secret**, add:
   - `TELEGRAM_BOT_TOKEN` = your bot token
   - `TELEGRAM_CHAT_ID` = your chat ID
4. Test: repo → **Actions → Kannada lesson → Run workflow** → choose `morning`.
   You should get a Telegram message within a minute.

### 3. Create a GitHub token for cron-job.org
1. GitHub → **Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**.
2. Repository access: **Only select repositories** → `kannada-tutor`.
3. Permissions → Repository permissions → **Actions: Read and write**.
4. Expiration: up to 1 year (set a calendar reminder to renew it).
5. Copy the token (`github_pat_...`).

### 4. Schedule with cron-job.org
Sign up at https://cron-job.org, then **Create cronjob** twice:

| Field | Morning job | Evening job |
|---|---|---|
| Title | Kannada morning | Kannada evening |
| URL | `https://api.github.com/repos/vickyrocky/kannada-tutor/actions/workflows/kannada.yml/dispatches` | same URL |
| Schedule | Every day, 09:00 | Every day, 20:30 |
| Time zone | Asia/Kolkata | Asia/Kolkata |

In **Advanced** for each job:
- **Request method:** `POST`
- **Headers:**
  - `Authorization: Bearer github_pat_...` (your token)
  - `Accept: application/vnd.github+json`
  - `Content-Type: application/json`
  - `User-Agent: cron-job-kannada`
- **Request body:**
  - Morning: `{"ref":"main","inputs":{"mode":"morning"}}`
  - Evening: `{"ref":"main","inputs":{"mode":"evening"}}`

Click **Test run** – a `204` response means success, and Telegram should ping you.

---

## Changing things
- **Start date:** edit `start_date` in `config.json` (Day 1 = that date), commit and push.
- **Resume after a gap:** `resume` in `config.json` says which lesson day falls on which
  date, e.g. `{"date": "2026-12-21", "lesson_day": 31}`. Before that date the last lesson stays current.
- **More/fewer phrases per day:** change `phrases_per_day`.
- **Quiz length:** change `quiz_size`. `review_days_ago` picks one phrase from each of those
  days; the rest are the phrases that have gone longest without being asked.
- **Preview locally:** `python send.py morning --dry-run --date 2026-11-25`
- **More phrases:** append to `phrases.json` (same format). When all phrases are
  used, the bot tells you, and evening review continues.

## Costs
All free: Telegram bot API, GitHub Actions (~1 min per run, well within the free
2,000 min/month for private repos), and cron-job.org.
