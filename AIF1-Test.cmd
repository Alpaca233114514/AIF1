@echo off
setlocal
pushd "%~dp0" || exit /b 1
python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
if errorlevel 1 (
  py -3 -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
  if errorlevel 1 (
    echo Install Python 3.10 or later and add it to PATH.
    if /i not "%~1"=="--no-pause" pause
    exit /b 1
  )
  py -3 -X utf8 quicktest.py
) else (
  python -X utf8 quicktest.py
)
set "result=%errorlevel%"
popd
if /i not "%~1"=="--no-pause" pause
exit /b %result%
