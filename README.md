# Riches Abode — Sell-Out Agent (Telegram)

A Telegram-first marketing agent to audit your site, analyze influencer audiences, and generate ready-to-paste Meta Ads copy (Feed + Stories, A/B variants) with ethical urgency — pure Python.

## Quick Start
1. Copy `.env.example` to `.env` and fill:
   - `TELEGRAM_BOT_TOKEN` (from @BotFather)
   - `OWNER_CHAT_ID` (your Telegram chat id)
   - `BRAND_URL` (already set to https://richesabode.com/)
2. Create venv & run:
```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python agent.py
```
3. In Telegram:
- `/start`, then `/intake`
- `/drive <link>` (Google Drive “Anyone with the link can view”) or upload a CSV (`filename,description`)
- `/discount Up to 50% Off`
- `/influencer https://instagram.com/...`
- `/launch` to generate ads
- `/momentum` and `/finalpush` for next phases

## Docker
```bash
docker build -t sellout-agent .
docker run --env-file .env --name sellout sellout-agent
```

## Notes
- Never commit your real `.env`.
- For dynamic sites, consider Playwright.
- For Drive/IG APIs, integrate the official SDKs when needed.
