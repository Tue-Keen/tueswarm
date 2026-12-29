@echo off
rem Starts the tueswarm dashboard on Windows. The first start installs everything.
setlocal
cd /d "%~dp0"

rem Ask for settings when there are none yet, or when no model is set in them.
if defined OPENAI_MODEL goto :configured
findstr /r /c:"^OPENAI_MODEL=[a-zA-Z0-9]" .env >nul 2>nul && goto :configured
echo No AI model is set up yet. Which one do you want to use?
echo   L = a local model in LM Studio (free, runs on this computer)
echo   O = OpenAI or another online service (needs an API key)
choice /c LO /n /m "Press L or O: "
if errorlevel 2 goto :online
if not errorlevel 1 goto :failed
if exist .env copy /y .env .env.old >nul
copy /y config\lmstudio.example.ini .env >nul || goto :failed
echo Using the LM Studio settings. Keep LM Studio open with its server on.
goto :configured

:online
if not exist .env copy .env.example .env >nul
echo Fill in OPENAI_MODEL and OPENAI_API_KEY, save the file, then run this again.
start "" notepad .env
pause
exit /b 0

:configured
rem A package that is needed does not install on Python 3.15 yet, and 3.14 was not tested.
set "FITS=import sys; sys.exit(not (3, 11) <= sys.version_info[:2] <= (3, 13))"
set "PY=.venv\Scripts\python.exe"
if not exist %PY% goto :create
%PY% -c "%FITS%" 2>nul && goto :packages
echo The Python environment here does not fit or is broken. Creating it again...

:create
echo Creating a Python environment...
for %%v in (3.13 3.12 3.11) do (
    py -%%v -c "%FITS%" >nul 2>nul && (
        py -%%v -m venv --clear .venv || goto :failed
        goto :packages
    )
)
python -c "%FITS%" 2>nul && (
    python -m venv --clear .venv || goto :failed
    goto :packages
)
echo.
echo Python 3.13 was not found. The newest version, 3.15, does not work with tueswarm yet.
echo You can keep yours and install 3.13 beside it:
echo   1. Open https://www.python.org/downloads/windows/
echo   2. Under Python 3.13, choose the newest one with a "Windows installer (64-bit)", and install it.
echo   3. Start this file again.
pause
exit /b 1

:packages
fc /b requirements.txt .venv\installed.txt >nul 2>nul && goto :run
echo Installing packages. This takes a few minutes the first time...
%PY% -m pip install --disable-pip-version-check -r requirements.txt || goto :failed
copy /y requirements.txt .venv\installed.txt >nul

:run
echo.
echo Opening http://localhost:8501 - keep this window open while you use the dashboard.
rem Opens the browser as soon as the page answers. The first start can take a while.
start "" /min powershell -NoProfile -Command "for ($i = 0; $i -lt 180; $i++) { try { (New-Object Net.Sockets.TcpClient).Connect('localhost', 8501); Start-Process 'http://localhost:8501'; break } catch { Start-Sleep 1 } }"
%PY% -m streamlit run app\main.py --server.headless true || goto :failed
exit /b 0

:failed
echo.
echo Something went wrong. The messages above say what.
pause
exit /b 1
