@echo off
chcp 65001 >nul
cd /d "%~dp0program"
rem Окрема база demo.db, яка одразу заповнюється вбудованими демонстраційними даними
python main.py demo.db --demo
if errorlevel 1 pause
