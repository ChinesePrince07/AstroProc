@echo off
rem Builds AstroProc.exe again, into the top of the AstroProc folder. Setup does this by itself (and again
rem after an update, only when AstroProc changed); this is the same as: setup.bat --only astrogui --rebuild-exe
setlocal
call "%~dp0..\..\setup.bat" --only astrogui --rebuild-exe --no-launch %*
set "RC=%ERRORLEVEL%"
pause
exit /b %RC%
