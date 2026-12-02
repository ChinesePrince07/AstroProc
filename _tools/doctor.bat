@echo off
rem Setup check: looks at what the tools depend on and names the fix for each problem.
rem Options are passed through, e.g.  doctor.bat --offline
setlocal
cd /d "%~dp0"
set "PY="
for %%t in (astrogui deepskyproc astroplan cometproc planetproc eclipseproc solarproc lunarproc) do (
  if not defined PY if exist "%%t\.venv\Scripts\python.exe" set "PY=%%t\.venv\Scripts\python.exe"
)
if not defined PY (
  where py >nul 2>nul && set "PY=py"
)
if defined PY (
  "%PY%" doctor.py %*
) else (
  echo No Python found. Run setup.bat in the AstroProc folder first.
)
echo.
pause
