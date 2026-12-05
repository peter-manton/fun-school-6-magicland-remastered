@echo off
setlocal
set "game=%~dp0build\Magicland-Win11"
if not exist "%game%\Magic.exe" (
    echo Magicland is missing. See README.md for setup.
    pause
    exit /b 1
)
if exist "%game%\drive.txt" (
    echo This installation uses the old drive mapping. See README.md to upgrade.
    pause
    exit /b 1
)
start "Magicland" /wait /d "%game%" "%game%\Magic.exe"
exit /b %errorlevel%
