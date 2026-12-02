@echo off
rem One-click setup for Windows: installs uv (a small Python manager) if needed, downloads Python 3.13,
rem gives every tool its own .venv, then starts AstroProc. Needs internet; nothing else installed first.
rem Run it again any time: tools that are ready are skipped. Options go to _tools\setup_all.py (e.g. --rebuild).
setlocal
cd /d "%~dp0"
set "UVEXE="
where uv >nul 2>nul && set "UVEXE=uv"
if not defined UVEXE if exist "%USERPROFILE%\.local\bin\uv.exe" set "UVEXE=%USERPROFILE%\.local\bin\uv.exe"
if not defined UVEXE if exist "%USERPROFILE%\.cargo\bin\uv.exe" set "UVEXE=%USERPROFILE%\.cargo\bin\uv.exe"
if not defined UVEXE (
  echo Installing uv ^(https://docs.astral.sh/uv^) ...
  powershell -NoProfile -ExecutionPolicy ByPass -Command "irm https://astral.sh/uv/install.ps1 | iex"
  if exist "%USERPROFILE%\.local\bin\uv.exe" set "UVEXE=%USERPROFILE%\.local\bin\uv.exe"
  if not defined UVEXE if exist "%USERPROFILE%\.cargo\bin\uv.exe" set "UVEXE=%USERPROFILE%\.cargo\bin\uv.exe"
)
if not defined UVEXE (
  echo Could not install uv. Check your internet connection, or install it from https://docs.astral.sh/uv
  pause
  exit /b 2
)
set "UV=%UVEXE%"
"%UVEXE%" run --python 3.13 --no-project _tools\setup_all.py %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" pause
exit /b %RC%
