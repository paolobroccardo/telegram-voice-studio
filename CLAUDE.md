# Voice Studio

A local web app that sends audio files as real Telegram voice notes from the user's own account (Telethon). See README.md.

## When the user says "start"
Run the start command below straight away, without asking, then confirm with the health check in one line.

## Run / check
- Start the app windowless, which also opens the browser:
  `Start-Process pythonw -ArgumentList '"<this folder>\server.py"' -WorkingDirectory '<this folder>'`
  There is also a desktop shortcut called "Voice Sender". If it's already running, launching it again just opens the page.
- URL: http://127.0.0.1:8765/
- Health check: `curl.exe -s -H "X-App: vs" http://127.0.0.1:8765/api/status`. `step: ready` means logged in.
- Restart after code changes: kill whatever listens on port 8765, then start again.
- Log: `%LOCALAPPDATA%\TelegramVoiceSender\log.txt`

## Rules
- Secrets (api_id/api_hash in config.json, the Telethon `session` file) live ONLY in `%LOCALAPPDATA%\TelegramVoiceSender\`. Never put them in this folder: it syncs to Dropbox and the GitHub repo is public.
- Every /api/ call needs the `X-App: vs` header, and the Host must be 127.0.0.1 or localhost. This is the guard against other websites calling the local server. Keep it.
- Only one TelegramClient may exist per session file. get_client() is locked, so don't create clients anywhere else.
- Voice notes: ffmpeg converts to OGG/Opus mono 48k, and we send our own DocumentAttributeAudio(voice=True, duration, waveform).
- Leave a 2 s delay between recipients when sending to several chats.
- The repo is github.com/paolobroccardo/telegram-voice-studio on the `main` branch. Commit only when asked.
