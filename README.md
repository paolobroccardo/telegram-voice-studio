# Voice Studio

Local web app: drop an audio file (MP3, WAV, M4A…), pick one or more Telegram chats, and send it from your own account as a real voice note (OGG/Opus, waveform, duration).

## Run

Double-click **Start Voice Sender.bat** (or the desktop shortcut). It runs in the background with no window and opens http://127.0.0.1:8765/ in your browser. Clicking it again while it runs just reopens the page.

To stop it, end `pythonw.exe` in Task Manager.

## First-time setup

1. Install Python 3 and ffmpeg, both on PATH.
2. Run `pip install -r requirements.txt`. The .bat does this for you.
3. Get `api_id` and `api_hash` from https://my.telegram.org/apps.
4. Start the app, paste the keys, and log in with your phone number, the code and your two-step password.

## Where secrets live

Keys, the login session and the log file are stored in `%LOCALAPPDATA%\TelegramVoiceSender\`. They are never kept in this folder or in git. To move to a new PC, set it up again, or copy that folder across.

## Files

- `server.py`: the aiohttp server and Telethon client. It converts the audio with ffmpeg and sends it.
- `index.html`: the whole UI.
- `Start Voice Sender.bat`: the launcher.
