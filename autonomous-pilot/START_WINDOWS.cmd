@echo off
cd /d "%~dp0"
echo Field Scout synthetic prototype. Do not enter actual customer data.
start "" http://127.0.0.1:8765/
py -3 archive.py --port 8765
if errorlevel 1 pause
