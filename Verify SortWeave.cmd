@echo off
setlocal
pushd "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo The SortWeave environment is not ready. Complete the setup described in the README.
    popd
    pause
    exit /b 2
)
".venv\Scripts\python.exe" "scripts\verify_local.py"
set "SORTWEAVE_CHECK_EXIT=%ERRORLEVEL%"
echo.
pause
popd
exit /b %SORTWEAVE_CHECK_EXIT%
