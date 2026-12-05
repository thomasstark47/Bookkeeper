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

## Voice input

Send a voice message (or an audio file) such as “noodle fifty” or “grab one
hundred twenty to office”. The bot replies with what it heard and saves it as a
cash expense, just like typing `noodle 50`. Spoken numbers, including decimals
(“coffee forty five point five”), are turned into digits.

- **`VOICE_ENABLED`:** `true` turns voice input on. `false` (the default)
  answers voice messages with a note that voice is off. faster-whisper is
  installed either way; the flag only decides whether it runs.
- **`MAX_VOICE_SECONDS`:** longer messages (default 30 seconds) are
  politely refused before they are downloaded.
- **Model size (`WHISPER_MODEL`):** entries are understood in English, so the
  English-only models are the best fit; the default is `small.en`. Rough
  figures on a modern CPU with `WHISPER_COMPUTE_TYPE=int8`:

  | Model | Download | RAM in use | 5-second message |
  | --- | --- | --- | --- |
  | `base.en` | ~145 MB | ~300 MB | under 1 s |
  | `small.en` | ~480 MB | ~600 MB | 1–3 s |
  | `medium.en` | ~1.5 GB | ~1.5 GB | 5–10 s |

  `small.en` is a good balance for a home server; use `base.en` on a
  Raspberry Pi or small VPS.
- **`WHISPER_LANGUAGE`:** `auto` (the default) lets Whisper detect the
  language; `en`, `th` or `my` fixes it. English-only (`.en`) models always
  transcribe English, so this only matters with a multilingual model such as
  `small`. Amounts are still read from digits and English number words only.
- **Model download:** the model is downloaded once, on the first voice
  message, into `data/models/` (`MODELS_DIR`), so that first reply is slow.
  With Docker Compose it is always kept in the mounted `./data` folder and
  survives rebuilds.
- **Privacy:** audio is transcribed on your own machine; nothing is sent to an
  outside service. Voice messages are processed in memory and never saved;
  only the transcribed text is kept with the expense.
- **Testing with your own recordings:** put them in `tests/fixtures/voice/`
  (git-ignored), optionally with a same-named `.txt` holding the expected
  entry (e.g. `noodle 50`), set `VOICE_ENABLED=true`, and run
  `python -m pytest -s tests/test_speech.py`.
