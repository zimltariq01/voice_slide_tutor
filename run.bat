@echo off
REM One-click launcher for Windows. Double-click this file.
cd /d "%~dp0"

REM 1) Create the virtual environment the first time
if not exist venv (
  echo Creating virtual environment...
  python -m venv venv || (echo Install Python from python.org and tick "Add Python to PATH". & pause & exit /b 1)
)
call venv\Scripts\activate.bat

REM 2) Install libraries only when requirements.txt has changed
fc /b requirements.txt venv\installed_requirements.txt >nul 2>&1
if errorlevel 1 (
  echo Installing libraries...
  python -m pip install --no-cache-dir --upgrade pip
  pip install --no-cache-dir -r requirements.txt || (echo pip install failed, see above. & pause & exit /b 1)
  copy /y requirements.txt venv\installed_requirements.txt >nul
)

REM 3) Make sure Ollama is running and the model is downloaded
where ollama >nul 2>&1 || (echo Install Ollama first: https://ollama.com/download & pause & exit /b 1)
ollama list >nul 2>&1 || (echo Starting Ollama... & start "" /min ollama serve & timeout /t 3 >nul)
for /f %%m in ('python -c "import config; print(config.LLM_MODEL)"') do set MODEL=%%m
ollama list | findstr /b /c:"%MODEL%" >nul || ollama pull %MODEL%
for /f %%m in ('python -c "import config; print(config.FAST_LLM_MODEL)"') do set FAST=%%m
ollama list | findstr /b /c:"%FAST%" >nul || (echo Downloading the fast model, about 1 GB, only once... & ollama pull %FAST%)

REM 4) Start the app (opens in your browser)
streamlit run app.py
pause
