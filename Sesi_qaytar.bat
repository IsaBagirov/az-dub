@echo off
chcp 65001 >nul
echo Windows səsi normal dinamiklərə qaytarılır...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0route_audio.ps1" -Mode speakers
timeout /t 3 >nul
