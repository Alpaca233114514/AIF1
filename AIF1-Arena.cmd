@echo off
setlocal
cd /d "%~dp0"
set "SITE="
if not exist "dist\Meow\site\season.json" if exist "site\season.json" set "SITE=site"
python -X utf8 tracks\arena_local.py %SITE% --review --open
if errorlevel 1 pause
