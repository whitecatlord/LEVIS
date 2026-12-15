@echo off
rem LEVIS Workspace 0.1.3 - stops the running app and reports only what Windows confirms.
rem STOPPED means the operating system reports that the server process has exited, with its exit code.
rem Exit code of this script: 0 stopped cleanly, 1 still running, 2 no app answered, 3 exited with an error, 4 unconfirmed.
cd /d "%~dp0"
setlocal
if exist pythons.cfg for /f "usebackq eol=# tokens=1,* delims==" %%a in ("pythons.cfg") do if /i "%%a"=="server" set "LEVIS_PYTHON=%%b"
if defined LEVIS_PYTHON goto usecfg
where py >nul 2>nul
if errorlevel 1 goto useplain
py -3 server.py --stop
goto done
:usecfg
"%LEVIS_PYTHON%" server.py --stop
goto done
:useplain
python server.py --stop
:done
set "CODE=%errorlevel%"
endlocal & exit /b %CODE%
