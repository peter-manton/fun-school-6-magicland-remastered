@echo off
setlocal
cd /d "%~dp0"
python scripts\patch_magicland.py %*
set "result=%errorlevel%"
pause
exit /b %result%
