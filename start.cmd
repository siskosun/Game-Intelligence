@echo off
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 -m game_intelligence serve --open
) else (
  python -m game_intelligence serve --open
)
if errorlevel 1 pause
