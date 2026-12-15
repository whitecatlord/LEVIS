@echo off
rem LEVIS Workspace 0.1.3 - starts the local app and opens it in your browser. Installs nothing.
rem Python for the server: pythons.cfg "server=", else LEVIS_PYTHON, else "py -3", else "python".
rem The exact solver may use a different Python: pythons.cfg "m2=" or LEVIS_M2_PYTHON.
rem To stop cleanly, press "Stop the app" in the page or run STOP-LEVIS-WORKSPACE.cmd.
cd /d "%~dp0"
setlocal
if exist pythons.cfg for /f "usebackq eol=# tokens=1,* delims==" %%a in ("pythons.cfg") do if /i "%%a"=="server" set "LEVIS_PYTHON=%%b"
if defined LEVIS_PYTHON goto usecfg
where py >nul 2>nul
if errorlevel 1 goto useplain
py -3 server.py %*
goto done
:usecfg
"%LEVIS_PYTHON%" server.py %*
goto done
:useplain
python server.py %*
:done
set "CODE=%errorlevel%"
echo LEVIS Workspace stopped with exit code %CODE%.
endlocal & exit /b %CODE%
