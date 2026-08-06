@echo off
setlocal EnableExtensions

if "%~1"=="" goto :usage

set "REMOTE_HOST=%~1"
set "SSH_PORT=%~2"
set "LOCAL_PORT=%~3"
set "REMOTE_APP_PORT=%~4"
if "%SSH_PORT%"=="" set "SSH_PORT=22"
if "%LOCAL_PORT%"=="" set "LOCAL_PORT=8501"
if "%REMOTE_APP_PORT%"=="" set "REMOTE_APP_PORT=8501"

echo Starting a loopback-only SSH tunnel to %REMOTE_HOST%.
echo Keep the tunnel window open while using The CRISPR Drawer.
start "CRISPR Drawer SSH tunnel" ssh -N -p "%SSH_PORT%" -L "127.0.0.1:%LOCAL_PORT%:127.0.0.1:%REMOTE_APP_PORT%" "%REMOTE_HOST%"

powershell.exe -NoLogo -NoProfile -Command "$deadline=(Get-Date).AddSeconds(30); while((Get-Date) -lt $deadline) { if((Test-NetConnection -ComputerName 127.0.0.1 -Port %LOCAL_PORT% -InformationLevel Quiet -WarningAction SilentlyContinue)) { exit 0 }; Start-Sleep -Milliseconds 500 }; exit 1"
if errorlevel 1 (
  echo The tunnel did not become ready within 30 seconds.
  echo Check the SSH tunnel window for connection or authentication errors.
  exit /b 1
)

start "The CRISPR Drawer" "http://127.0.0.1:%LOCAL_PORT%"
exit /b 0

:usage
echo Usage: %~nx0 user@server [ssh-port] [local-port] [remote-app-port]
echo Example: %~nx0 researcher@crispr-vm 22 8501 8501
exit /b 2
