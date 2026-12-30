@echo off
rem Windows setup for tinyasr-python: finds Python 3 and runs setup.py.
rem Same steps as setup.sh: build lib\tinyasr.dll, download the models, create .venv.
setlocal

py -3 --version >nul 2>nul
if not errorlevel 1 goto use_py
python --version >nul 2>nul
if not errorlevel 1 goto use_python
python3 --version >nul 2>nul
if not errorlevel 1 goto use_python3

echo missing python - install Python 3.10+ from https://www.python.org/downloads/ and tick "Add python.exe to PATH". 1>&2
exit /b 1

:use_py
py -3 "%~dp0setup.py" %*
goto done

:use_python
python "%~dp0setup.py" %*
goto done

:use_python3
python3 "%~dp0setup.py" %*
goto done

:done
set "RC=%ERRORLEVEL%"
endlocal & exit /b %RC%
