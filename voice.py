# The teacher's voice (text -> speech) and your voice (speech -> text).
# Voices, best first: Edge (natural, online) -> Piper (clear, offline) -> espeak-ng / system voice.
import asyncio
import hashlib
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import wave
from concurrent.futures import ThreadPoolExecutor

import numpy as np
try:
    import sounddevice as sd
except OSError:
    sd = None
from faster_whisper import WhisperModel, decode_audio

import config

HERE = os.path.dirname(os.path.abspath(__file__))
_edge_offline_until = 0           # after an Edge failure, skip it for 5 minutes
_piper_voice = None
_piper_lock = threading.Lock()
_prefetcher = ThreadPoolExecutor(max_workers=2)   # makes upcoming audio in the background
_pending = {}                     # audio being made right now: key -> future
_whisper, _whisper_lock = {}, threading.Lock()
last_engine, last_error = "", ""   # shown in the sidebar


# ---------- The three voice engines ----------

def _edge(text, path, speed, edge_voice=None):
    import edge_tts
    rate = f"{int(round((speed - 1) * 100)):+d}%"
    async def run():
        await edge_tts.Communicate(text, edge_voice or config.EDGE_VOICE, rate=rate).save(path)
    asyncio.run(asyncio.wait_for(run(), timeout=config.EDGE_TIMEOUT))


def piper_model_path():
    return os.path.join(config.VOICES_DIR, config.PIPER_VOICE + ".onnx")


def piper_ready():
    try:
        try:
            import piper_tts  # noqa: F401  (new package name)
        except ImportError:
            import piper      # noqa: F401  (old package name)
        return os.path.exists(piper_model_path())
    except ImportError:
        return False


def download_piper_voice():
    """Download the offline Piper voice once (about 60 MB)."""
    model = piper_model_path()
    if os.path.exists(model) and os.path.exists(model + ".json"):
        return True
    os.makedirs(config.VOICES_DIR, exist_ok=True)
    locale, name, quality = config.PIPER_VOICE.split("-")
    url = (f"https://huggingface.co/rhasspy/piper-voices/resolve/main/"
           f"{locale.split('_')[0]}/{locale}/{name}/{quality}/{config.PIPER_VOICE}.onnx")
    print("Downloading offline voice (about 60 MB, only once)...")
    for ext in [".json", ""]:
        urllib.request.urlretrieve(url + ext, model + ext + ".part")
        os.replace(model + ext + ".part", model + ext)
    return True


def _piper(text, path, speed):
    global _piper_voice
    try:
        from piper_tts import PiperVoice, SynthesisConfig
    except ImportError:
        from piper import PiperVoice, SynthesisConfig
    with _piper_lock:
        if _piper_voice is None:
            _piper_voice = PiperVoice.load(piper_model_path())
        with wave.open(path, "wb") as w:
            _piper_voice.synthesize_wav(text, w, syn_config=SynthesisConfig(length_scale=1 / speed))


def _system(text, path, speed, lang="en-us"):
    """Last resort. Mac: 'say'. Linux: espeak-ng. Windows: pyttsx3."""
    rate = str(int(config.TTS_RATE * speed))
    espeak = shutil.which("espeak-ng") or shutil.which("espeak")
    if sys.platform == "darwin":
        cmd = ["say", "-r", rate, "-o", path, "--data-format=LEI16@22050", text]
    elif sys.platform.startswith("linux") and espeak:
        cmd = [espeak, "-v", lang, "-s", rate, "-w", path, text]
    else:
        cmd = [sys.executable, os.path.join(HERE, "tts_worker.py"), text, path, rate]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        raise RuntimeError((result.stderr or result.stdout).strip()[-300:])


ENGINES = {"edge": (_edge, ".mp3"), "piper": (_piper, ".wav"), "system": (_system, ".wav")}


def engine_order(choice, voice=""):
    """Which engines to try, best first."""
    if choice == "edge":         # English falls back to the clear Piper voice
        edge = ["edge"] if time.time() > _edge_offline_until else []   # Edge failed: retry in 5 min
        if voice.startswith("en-"):
            return edge + ["piper"] if piper_ready() else ["edge"]
        return edge + ["system"]    # other languages: basic espeak-ng voice, better than silence
    if choice == "piper":
        return ["piper", "system"]
    if choice == "system":
        return ["system"]
    order = []
    if time.time() > _edge_offline_until:
        order.append("edge")
    if piper_ready():
        order.append("piper")
    return order + ["system"]


# ---------- Text -> speech ----------

def speech_file(text, engine="auto", speed=1.0, edge_voice=None):
    """Return the path of an audio file for this text (made once, then cached)."""
    global _edge_offline_until, last_engine, last_error
    os.makedirs(config.AUDIO_DIR, exist_ok=True)
    edge_voice = edge_voice or config.EDGE_VOICE
    errors = []
    for name in engine_order(engine, edge_voice):
        make, ext = ENGINES[name]
        key = hashlib.md5(f"{text}|{name}|{speed}|{edge_voice}|{config.PIPER_VOICE}".encode()).hexdigest()
        path = os.path.join(config.AUDIO_DIR, key + ext)
        if os.path.exists(path):
            last_engine = name
            return path
        tmp = f"{path}.{threading.get_ident()}.tmp{ext}"
        try:
            if name == "edge":
                make(text, tmp, speed, edge_voice)
            elif name == "system" and not edge_voice.startswith("en-"):
                make(text, tmp, speed, edge_voice[:2])   # ur, hi, ar, es, fr
            else:
                make(text, tmp, speed)
            if os.path.getsize(tmp) < 100:
                raise RuntimeError("empty audio")
            os.replace(tmp, path)   # atomic: never a half-written file
            last_engine, last_error = name, ""
            return path
        except Exception as e:
            errors.append(f"{name}: {e}")
            if name == "edge":
                last_error = f"Edge voice failed (internet needed): {e}"
            if name == "edge":
                _edge_offline_until = time.time() + 300
            if os.path.exists(tmp):
                os.remove(tmp)
    raise RuntimeError("Text-to-speech failed. " + " | ".join(errors) +
                       " -- Check your internet, or pick 'Clear, offline (Piper)' in the sidebar.")


def prefetch(text, engine="auto", speed=1.0, edge_voice=None):
    """Start making the audio now, so it is ready when the teacher needs it."""
    key = (text, engine, speed, edge_voice)
    if key not in _pending:
        _pending[key] = _prefetcher.submit(speech_file, *key)


def trim_silence(pcm, level=0.01, keep=0.03):
    """Cut the silence at the start and end of a clip (so sentences flow without gaps)."""
    loud = np.flatnonzero(np.abs(pcm) > level)
    if len(loud) == 0:
        return pcm
    k = int(keep * config.PLAY_RATE)
    return pcm[max(0, loud[0] - k): loud[-1] + k]


def get_speech(text, engine="auto", speed=1.0, edge_voice=None):
    """The teacher's voice for this text as numbers (float32, PLAY_RATE), ready to play."""
    job = _pending.pop((text, engine, speed, edge_voice), None)
    path = None
    if job is not None and not job.cancel():
        try:
            path = job.result()      # already being made: just wait for it
        except Exception:
            path = None              # try once more below
    if path is None:
        path = speech_file(text, engine, speed, edge_voice)
    return trim_silence(decode_audio(path, sampling_rate=config.PLAY_RATE))


# ---------- Microphone ----------

def record_until_silence():
    """Record from the mic. Stops when you are quiet for a moment.
    Returns a float32 numpy array (16 kHz), or None if nothing was said."""
    sr = config.SAMPLE_RATE
    block = int(sr * 0.1)            # read 0.1 second at a time
    chunks, heard, silent = [], False, 0.0
    with sd.InputStream(samplerate=sr, channels=1, dtype="float32") as stream:
        while True:
            data, _ = stream.read(block)
            chunks.append(data[:, 0].copy())
            loud = float(np.sqrt(np.mean(data ** 2))) > config.SILENCE_THRESHOLD
            if loud:
                heard, silent = True, 0.0
            else:
                silent += 0.1
            total = len(chunks) * 0.1
            if not heard and total > config.WAIT_FOR_SPEECH_SECONDS:
                return None
            if heard and silent >= config.SILENCE_SECONDS:
                break
            if total >= config.MAX_RECORD_SECONDS:
                break
    return np.concatenate(chunks)


# ---------- Speech -> text ----------

def load_whisper(size=config.WHISPER_SIZE):
    """Load the speech model once and keep it in memory."""
    with _whisper_lock:
        if size not in _whisper:
            _whisper[size] = WhisperModel(size, device=config.WHISPER_DEVICE,
                                          compute_type=config.WHISPER_COMPUTE)
        return _whisper[size]


def transcribe(audio, size=config.WHISPER_SIZE, language=None, hint=""):
    """Your speech -> English text.
    language: what you speak ("ur", "hi", ...). None = detect it. Knowing it is much more accurate.
    hint: words from the slides, so technical words are spelled right."""
    model = load_whisper(size)
    if language == "en":
        language = None    # students often mix English and Urdu: let whisper detect it
    segments, info = model.transcribe(audio, task="translate", language=language,
                                      beam_size=1 if size in ("tiny", "base") else 3,
                                      vad_filter=True, condition_on_previous_text=False,
                                      initial_prompt=hint or None)
    good = [s.text for s in segments if s.no_speech_prob < 0.6 and s.avg_logprob > -1.0]
    return " ".join(good).strip(), info.language


def listen(size=config.WHISPER_SIZE, language=None, hint=""):
    """Record and transcribe (used by check_setup.py). Returns (text, language)."""
    audio = record_until_silence()
    if audio is None:
        return "", ""
    return transcribe(audio, size, language, hint)
