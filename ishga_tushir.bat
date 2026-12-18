@echo off
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
echo Do'kon boti ishga tushdi. To'xtatish uchun shu oynani yoping.
.venv\Scripts\python.exe bot.py
pause
