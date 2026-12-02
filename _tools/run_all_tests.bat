@echo off
rem Runs every tool's tests (astrocore, deepskyproc, cometproc, astroplan, planetproc, solarproc, lunarproc, eclipseproc, astrogui) with each tool's own Python.
rem Options are passed through, e.g.  run_all_tests.bat --quick   or   --install-pytest
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 run_all_tests.py %*
) else (
  python run_all_tests.py %*
)
echo.
pause
