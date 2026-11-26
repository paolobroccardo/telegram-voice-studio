@echo off
cd /d "%~dp0"
python -c "import telethon, aiohttp" 2>nul || python -m pip install -r requirements.txt
start "" pythonw server.py
