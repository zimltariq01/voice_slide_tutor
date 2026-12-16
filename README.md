# 🎓 Voice Slide Tutor

An AI teacher that explains your lecture slides out loud like a live teacher. Just start talking
when you have a doubt: the teacher stops, listens (English, Urdu, Hindi, Arabic and more), answers
from your slides only, asks "Is it clear?", and carries on from the exact sentence. At the end you
get a revision sheet. Everything is free and runs on your laptop (the Edge voice needs internet).

**Live Demo:** [https://ds-lab-beige.vercel.app/](https://voiceslidetutor-98ckvrhyfdqpkcvbbgvnsq.streamlit.app/)
## Files

| File | What it does |
|---|---|
| `app.py` | The app screen (run this) |
| `tutor.py` | The live lecture: explain, listen, answer, resume (runs in the background) |
| `online.py` | Optional free online AI (Gemini or Groq) for fast, fluent teaching |
| `live_audio.py` | Plays the teacher's voice on your speakers and keeps the mic listening |
| `teacher.py` | All questions sent to the AI teacher (Ollama), with "slides only" rules |
| `voice.py` | Teacher's voice (text to speech) and your voice (speech to text) |
| `slides.py` | Reads PDF / PPTX slides, with OCR for picture slides |
| `config.py` | All settings: models, languages, voice, mic sensitivity |
| `tts_worker.py` | Small helper for the Windows offline voice |
| `check_setup.py` | Tests your setup before you run the app |
| `run.sh` / `run.bat` | One-click launchers for Linux/Mac and Windows |
| `data/` | Saved doubts, revision sheets, and explanations already written (reused next time) |

## Quick start

1. Install **Python 3.9+** and **Ollama** (https://ollama.com/download).
2. Linux only: `sudo apt install python3-venv espeak-ng libportaudio2 ffmpeg tesseract-ocr`
3. Start the app: **Linux / Mac:** `bash run.sh`  ·  **Windows:** double-click `run.bat`

The launcher installs everything the first time, starts Ollama, downloads the two AI models
(`qwen2.5:3b` for careful answers, `qwen2.5:1.5b` for fast explanations) and opens the app at
http://localhost:8501.

## How to use it

1. Upload your PDF or PPTX in the sidebar and press **▶️ Start**.
2. The teacher explains each slide. The voice comes from your **laptop speakers** (not the browser).
3. **Have a doubt? Just start talking.** The teacher stops at once and listens. You can also press
   **Space**, the **✋ Doubt** button, or type your doubt in the box at the bottom.
4. The teacher answers from your slides only. If the answer is not in the slides, it says so.
5. Say **"okay"** (or "theek hai", "clear", "continue") and the lecture goes on from the exact sentence.
6. Change the **teaching language** any time. The teacher stops, says "Okay, now in Urdu" (in that language),
   and continues the same slide in the new language with a native voice.
7. Press **🏁 Finish** for your revision sheet (saved in `data/`).

## Faster, fluent teaching: free online AI (recommended)
A small AI on a laptop is slow and writes weak Urdu. A free online AI is much faster and much
more natural in Urdu, Hindi and Arabic. Without a key (or without internet) the offline Ollama AI is used.
1. Open https://aistudio.google.com/apikey and sign in with your Google account.
2. Click **Create API key** and copy it.
3. In the app sidebar, under **AI brain**, pick **Online: Google Gemini** and paste the key.
The key is saved only on your laptop (data/online_key.json). Your slide text is sent to Google.
Groq works the same way: https://console.groq.com/keys

## Speed: what to expect on a normal laptop (no graphics card)

- The **first slide** takes a few seconds to start. After that, the next 3 slides are prepared in the
  background while the teacher talks, so slides follow each other without waiting
  (the screen shows "slides ready ahead").
- Explanations are saved. Opening the **same slides again** starts instantly.
- A **doubt** takes about 3 to 6 seconds to understand your voice and 3 to 8 seconds before the answer
  starts. This is the honest limit of running the AI on a CPU.

## Languages: honest note
The voices (Edge) are native speakers in every language. The text is written by a small local AI:
English is the best. Urdu, Hindi and Arabic use the bigger model (`qwen2.5:3b`) and are understandable
but can have small grammar mistakes. If your laptop has 16 GB RAM, set `NON_ENGLISH_MODEL = "qwen2.5:7b"`
in config.py and run `ollama pull qwen2.5:7b` for clearly better Urdu/Hindi/Arabic (2 to 3 times slower).
Roman Urdu is read by an Indian English voice, so Urdu script sounds more natural.

## Hands-free interrupt: best with earphones

With laptop speakers, the microphone also hears the teacher. The app learns how loud that echo is
and only stops when you are clearly louder, but **earphones work much better**.
- Teacher stops by itself? Choose **Interrupt sensitivity: Low** in the sidebar.
- Teacher does not hear you? Choose **High**, or speak a bit closer to the mic.
- Linux tip (real echo cancelling, free): `pactl load-module module-echo-cancel` and then pick the
  "echo cancelled" microphone and speakers in your sound settings.
- You can switch hands-free off in the sidebar and use Space / the Doubt button instead.

## Problems?

| Problem | Fix |
|---|---|
| No sound | Check the laptop volume and the output device. Press 🔊 Test voice in the sidebar. |
| "Is Ollama running?" error | Open the Ollama app, or run `ollama serve` in another terminal. |
| Voice error "Edge voice failed" | Edge needs internet. Or pick "Clear, offline (Piper)" in the sidebar. |
| Your speech is not understood | Pick the language you speak in the dropdown (this helps a lot). For even better Urdu on a strong laptop, set `WHISPER_SIZE = "medium"` in config.py. |
| Teacher says things not on the slide | It now uses only the slide text, but small AI models still make mistakes. Turn off ⚡ Fast mode for the bigger model. |
| Teacher says "Slide has no text" | Your slides are pictures. Install Tesseract (step 2), then upload the slides again. |
| `./run.sh: Permission denied` | Start it with `bash run.sh`. |
