@echo off
setlocal
cd /d "%~dp0"
echo AIF1  /  LOCAL RACE
echo 1   Watch Attack vs Vector    1 lap
echo 2   Player vs Vector          Gamepad or WASD + Left Shift
echo 3   Two players               Gamepads or WASD + Left Shift  /  Arrows + Right Shift
echo 4   Daily race                12 laps - Attack, Pace, Vector
choice /c 1234 /n /m "Select mode [1-4] "
if errorlevel 4 (
  python -X utf8 tracks/race.py --live --mode short tracks/drivers/attack.py tracks/drivers/pace.py tracks/drivers/vector.py
) else if errorlevel 3 (
  python -X utf8 tracks/race.py --humans 2
) else if errorlevel 2 (
  python -X utf8 tracks/race.py --humans 1
) else (
  python -X utf8 tracks/race.py --live
)
if errorlevel 1 pause
