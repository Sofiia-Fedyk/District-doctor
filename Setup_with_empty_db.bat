@echo off
chcp 65001 >nul
cd /d "%~dp0program"
rem Порожня база zahyst.db: дані вносяться вручну або імпортом з папки Демо_дані
python main.py zahyst.db
if errorlevel 1 pause
