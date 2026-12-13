@echo off
setlocal
cd /d "%~dp0"
echo AIF1  /  LOCAL RACE
echo 1   Watch AI vs AI
echo 2   Player vs AI     Gamepad or WASD + Left Shift
echo 3   Two players      Gamepads or WASD + Left Shift  /  Arrows + Right Shift
choice /c 123 /n /m "Select mode [1-3] "
if errorlevel 3 (
  python -X utf8 tracks/race.py --humans 2
) else if errorlevel 2 (
  python -X utf8 tracks/race.py --humans 1
) else (
  python -X utf8 tracks/race.py --live
)
if errorlevel 1 pause
