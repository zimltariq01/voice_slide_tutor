#!/usr/bin/env bash
# One-click launcher for Linux / Mac.  First time: chmod +x run.sh   Then: ./run.sh
cd "$(dirname "$0")" || exit 1

# 1) Create the virtual environment the first time
if [ ! -d venv ]; then
  echo "Creating virtual environment..."
  python3 -m venv venv || { echo "Python 3 is missing. Install python3 and python3-venv."; exit 1; }
fi
source venv/bin/activate

# 2) Install libraries only when requirements.txt has changed (no cache = saves disk space)
if ! cmp -s requirements.txt venv/installed_requirements.txt; then
  echo "Installing libraries..."
  pip install --no-cache-dir --upgrade pip
  pip install --no-cache-dir -r requirements.txt || { echo "pip install failed (see above)."; exit 1; }
  cp requirements.txt venv/installed_requirements.txt
fi

# Edge voice changes often: keep edge-tts up to date (quick, needs internet)
pip install --no-cache-dir -q -U edge-tts >/dev/null 2>&1 || true

# Offline Piper voice (about 60 MB, downloaded once)
python -c "import voice; voice.download_piper_voice()" 2>/dev/null || echo "Tip: offline Piper voice not downloaded (no internet?)"

# 3) System tools: show a tip if one is missing
command -v espeak-ng >/dev/null || echo "Tip: offline voice needs:  sudo apt install espeak-ng"
command -v tesseract >/dev/null || echo "Tip: OCR for picture slides needs:  sudo apt install tesseract-ocr"

# 4) Make sure Ollama is running and the model is downloaded
command -v ollama >/dev/null || { echo "Install Ollama first: https://ollama.com/download"; exit 1; }
if ! ollama list >/dev/null 2>&1; then
  echo "Starting Ollama..."
  nohup ollama serve >/dev/null 2>&1 &
  sleep 3
fi
MODEL=$(python -c "import config; print(config.LLM_MODEL)")
ollama list | grep -q "^$MODEL" || ollama pull "$MODEL"
FAST=$(python -c "import config; print(config.FAST_LLM_MODEL)")
ollama list | grep -q "^$FAST" || { echo "Downloading the fast model (about 1 GB, only once)..."; ollama pull "$FAST" || echo "Tip: fast model not downloaded, the app will use the normal one."; }

# 5) Start the app (opens in your browser)
streamlit run app.py
