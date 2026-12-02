@echo off
cd /d "%~dp0"
echo Field Scout synthetic prototype. Do not enter actual customer data.
py -3 launch.py
if errorlevel 1 pause
