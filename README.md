# Finance Bot

Self-hosted, open-source Telegram bot for tracking personal spending
(bank slips, text, and voice).

## Quick start

1. Create a bot with @BotFather and copy the token.
2. `cp .env.example .env` and fill in `BOT_TOKEN` and `ALLOWED_USER_IDS`.
3. Run:
   - Local: `pip install -r requirements.txt` then `python -m bot`
   - Docker: `docker compose up -d`

## License
MIT
