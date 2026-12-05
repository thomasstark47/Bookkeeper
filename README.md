# Finance Bot

Self-hosted, open-source Telegram bot for tracking personal spending
(bank slips, text, and voice).

## Quick start

1. Create a bot with @BotFather and copy the token.
2. `cp .env.example .env` and fill in `BOT_TOKEN` and `ALLOWED_USER_IDS`.
3. Run:
   - Local: `pip install -r requirements.txt` then `python -m bot`
   - Docker: `docker compose up -d`

## Slip input

Send a bank transfer slip as a photo, or as a JPEG/PNG file, with an optional
caption such as `lunch`. The bot reads the slip and saves it as a bank expense.

- **Supported slips:** screenshots from Thai banking apps (the QR code on the
  slip stops the same slip being saved twice) and other slips with an amount
  like `1,250.00` in English, Thai or Myanmar layouts. The built-in OCR reads
  digits and English text well; Thai and Burmese words may not be read.
- **`OCR_ENABLED`:** `true` reads the amount, date/time and receiver from the
  slip image. `false` (the default) only reads the QR code, so the bot asks
  you to type the amount. The OCR libraries are installed either way (they
  are in `requirements.txt` and the Docker image); the flag only decides
  whether OCR runs, which takes about half a second per slip.
- **Where images go:** slip images are saved in `data/slips/YYYY/MM/`
  (`SLIPS_DIR`). With Docker Compose they are always kept in the mounted
  `./data` folder. `data/` is git-ignored and left out of the Docker image, so
  slip images are never committed. To test OCR on real slips, put them in
  `tests/fixtures/slips/` (also git-ignored) and run `python -m pytest -s
  tests/test_slip_reader.py`.
