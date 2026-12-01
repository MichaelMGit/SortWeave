@echo off
setlocal
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "%~dp0scripts\create_windows_shortcut.ps1"
set "SORTWEAVE_SHORTCUT_EXIT=%ERRORLEVEL%"
if not "%SORTWEAVE_SHORTCUT_EXIT%"=="0" (
    echo.
    echo Shortcut creation failed. Read the error above and check the setup in README.md.
)
echo.
pause
exit /b %SORTWEAVE_SHORTCUT_EXIT%
