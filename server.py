"""Telegram Voice Sender - local web app.

Drop an audio file, pick one or more chats, send it as a real voice note
from your own Telegram account.

Secrets (api_id, api_hash, login session) are stored OUTSIDE Dropbox in
%LOCALAPPDATA%\\TelegramVoiceSender.
"""
import asyncio
import json
import logging
import os
import socket
import subprocess
import sys
import tempfile
import webbrowser
from pathlib import Path

from aiohttp import web
from telethon import TelegramClient, errors
from telethon.tl.types import DocumentAttributeAudio, User, Chat, Channel
from telethon.utils import encode_waveform, get_display_name

HOST, PORT = "127.0.0.1", 8765
APP_DIR = Path(__file__).parent
DATA_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "TelegramVoiceSender"
DATA_DIR.mkdir(parents=True, exist_ok=True)
CONFIG = DATA_DIR / "config.json"
SESSION = str(DATA_DIR / "session")
SEND_DELAY = 2.0  # seconds between recipients, so it never looks like spam

# Runs windowless (pythonw): send output to a log file instead of nowhere.
LOG = DATA_DIR / "log.txt"
if sys.stdout is None or sys.stderr is None:
    sys.stdout = sys.stderr = open(LOG, "a", encoding="utf-8", buffering=1)
logging.basicConfig(level=logging.WARNING, stream=sys.stderr,
                    format="%(asctime)s %(levelname)s %(message)s")

state = {"client": None, "phone": None, "phone_hash": None, "dialogs": {}}


# ---------- config / client ----------
def load_config():
    if CONFIG.exists():
        return json.loads(CONFIG.read_text())
    return {}


_client_lock = asyncio.Lock()


async def get_client():
    async with _client_lock:  # only ever one client on the session file
        if state["client"] is None:
            cfg = load_config()
            if not cfg.get("api_id"):
                return None
            client = TelegramClient(SESSION, int(cfg["api_id"]), cfg["api_hash"],
                                    device_model="Voice Sender", app_version="1.0")
            await client.connect()
            state["client"] = client
        elif not state["client"].is_connected():
            await state["client"].connect()
        return state["client"]


# ---------- audio ----------
def run(cmd):
    return subprocess.run(cmd, capture_output=True, check=True,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def convert(src: Path, dst: Path):
    """Any audio -> OGG/Opus mono 48k (what Telegram voice notes use)."""
    run(["ffmpeg", "-y", "-i", str(src), "-vn", "-ac", "1", "-ar", "48000",
         "-c:a", "libopus", "-b:a", "64k", "-application", "voip", str(dst)])


def duration_and_waveform(path: Path):
    raw = run(["ffmpeg", "-i", str(path), "-f", "s16le", "-ac", "1",
               "-ar", "8000", "-"]).stdout
    samples = memoryview(raw).cast("h")
    n = len(samples)
    duration = max(1, round(n / 8000))
    bars = 100
    step = max(1, n // bars)
    peaks = [max((abs(s) for s in samples[i:i + step]), default=0)
             for i in range(0, step * bars, step)][:bars]
    top = max(peaks) or 1
    wave = bytes(min(31, int(p * 31 / top)) for p in peaks)
    return duration, encode_waveform(wave)


# ---------- security: only this page may call the API ----------
@web.middleware
async def guard(request, handler):
    host = request.headers.get("Host", "")
    if host not in (f"127.0.0.1:{PORT}", f"localhost:{PORT}"):
        return web.Response(status=403, text="Forbidden")
    if request.path.startswith("/api/") and request.headers.get("X-App") != "vs":
        return web.Response(status=403, text="Forbidden")
    return await handler(request)


def err(msg, status=400):
    return web.json_response({"error": msg}, status=status)


# ---------- routes ----------
async def index(request):
    return web.FileResponse(APP_DIR / "index.html")


async def status(request):
    client = await get_client()
    if client is None:
        return web.json_response({"step": "keys"})
    if not await client.is_user_authorized():
        return web.json_response({"step": "phone"})
    me = await client.get_me()
    return web.json_response({"step": "ready", "me": get_display_name(me)})


async def save_keys(request):
    body = await request.json()
    api_id = str(body.get("api_id", "")).strip()
    api_hash = str(body.get("api_hash", "")).strip()
    if not api_id.isdigit() or len(api_hash) != 32:
        return err("api_id must be a number and api_hash 32 characters.")
    CONFIG.write_text(json.dumps({"api_id": api_id, "api_hash": api_hash}))
    if state["client"]:
        await state["client"].disconnect()
        state["client"] = None
    await get_client()
    return web.json_response({"ok": True})


async def send_code(request):
    phone = (await request.json()).get("phone", "").strip()
    client = await get_client()
    try:
        sent = await client.send_code_request(phone)
    except Exception as e:
        return err(str(e))
    state["phone"], state["phone_hash"] = phone, sent.phone_code_hash
    return web.json_response({"ok": True})


async def sign_in(request):
    body = await request.json()
    client = await get_client()
    try:
        if body.get("password"):
            await client.sign_in(password=body["password"])
        else:
            await client.sign_in(state["phone"], body.get("code", "").strip(),
                                 phone_code_hash=state["phone_hash"])
    except errors.SessionPasswordNeededError:
        return web.json_response({"need_password": True})
    except Exception as e:
        return err(str(e))
    return web.json_response({"ok": True})


async def logout(request):
    client = await get_client()
    if client:
        await client.log_out()
        await client.disconnect()
    state["client"] = None
    return web.json_response({"ok": True})


async def dialogs(request):
    client = await get_client()
    out, state["dialogs"] = [], {}
    async for d in client.iter_dialogs(limit=None):
        e = d.entity
        if isinstance(e, User):
            if e.bot or e.deleted:
                continue
            kind = "Saved" if e.is_self else "Person"
        elif isinstance(e, Channel) and e.broadcast:
            if not (e.creator or (e.admin_rights and e.admin_rights.post_messages)):
                continue
            kind = "Channel"
        elif isinstance(e, (Chat, Channel)):
            kind = "Group"
        else:
            continue
        state["dialogs"][str(d.id)] = e
        out.append({"id": str(d.id), "name": d.name or "(no name)", "kind": kind,
                    "username": getattr(e, "username", None) or ""})
    return web.json_response(out)


async def send(request):
    client = await get_client()
    reader = await request.multipart()
    ids, caption, src = [], "", None
    tmp = Path(tempfile.mkdtemp(prefix="tvs_"))
    async for part in reader:
        if part.name == "ids":
            ids = json.loads(await part.text())
        elif part.name == "caption":
            caption = (await part.text()).strip()
        elif part.name == "file":
            src = tmp / ("input" + Path(part.filename or "a.mp3").suffix)
            with open(src, "wb") as f:
                while chunk := await part.read_chunk():
                    f.write(chunk)
    if not src or not ids:
        return err("Need a file and at least one recipient.")

    ogg = tmp / "voice.ogg"
    try:
        await asyncio.to_thread(convert, src, ogg)
        duration, waveform = await asyncio.to_thread(duration_and_waveform, ogg)
    except subprocess.CalledProcessError:
        return err("Could not convert that file. Is it an audio file?")

    uploaded = await client.upload_file(ogg, file_name="voice.ogg")
    attrs = [DocumentAttributeAudio(duration=duration, voice=True, waveform=waveform)]
    results = []
    for i, cid in enumerate(ids):
        entity = state["dialogs"].get(cid)
        try:
            if entity is None:
                raise ValueError("Unknown chat - reload the list")
            await client.send_file(entity, uploaded, voice_note=True,
                                   attributes=attrs, caption=caption or None,
                                   mime_type="audio/ogg")
            results.append({"id": cid, "ok": True})
        except errors.FloodWaitError as e:
            results.append({"id": cid, "ok": False,
                            "error": f"Telegram says wait {e.seconds}s"})
        except Exception as e:
            results.append({"id": cid, "ok": False, "error": str(e)})
        if i < len(ids) - 1:
            await asyncio.sleep(SEND_DELAY)

    for p in tmp.iterdir():
        p.unlink(missing_ok=True)
    tmp.rmdir()
    return web.json_response({"results": results, "duration": duration})


async def on_startup(app):
    try:
        await get_client()
    except Exception:
        logging.exception("startup connect failed")
    if not os.environ.get("TVS_NO_BROWSER"):
        asyncio.get_running_loop().call_later(
            0.5, webbrowser.open, f"http://{HOST}:{PORT}/")


def already_running():
    with socket.socket() as s:
        return s.connect_ex((HOST, PORT)) == 0


def main():
    url = f"http://{HOST}:{PORT}/"
    if already_running():  # second click: just show the page
        webbrowser.open(url)
        return
    app = web.Application(middlewares=[guard], client_max_size=200 * 1024 * 1024)
    app.on_startup.append(on_startup)
    app.add_routes([
        web.get("/", index),
        web.get("/api/status", status),
        web.post("/api/keys", save_keys),
        web.post("/api/send-code", send_code),
        web.post("/api/sign-in", sign_in),
        web.post("/api/logout", logout),
        web.get("/api/dialogs", dialogs),
        web.post("/api/send", send),
    ])
    web.run_app(app, host=HOST, port=PORT, print=None)


if __name__ == "__main__":
    main()
