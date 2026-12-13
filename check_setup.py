# Checks that every tool works BEFORE you start the app.
# Run:  python check_setup.py
import os
import sys

import config

os.makedirs(config.AUDIO_DIR, exist_ok=True)
def ok(msg): print("  [OK]  ", msg)
def bad(msg): print("  [FAIL]", msg)

print("\n1) Python libraries")
try:
    import streamlit, pymupdf, pptx, ollama, faster_whisper, numpy
    ok("all libraries imported")
except ImportError as e:
    bad(f"missing library: {e}. Run: pip install -r requirements.txt")
    sys.exit()

print("\n2) Ollama (the AI teacher)")
try:
    reply = ollama.chat(model=config.LLM_MODEL,
                        messages=[{"role": "user", "content": "Say hello to a student in one short sentence."}])
    ok(f"{config.LLM_MODEL} says: {reply['message']['content'].strip()}")
except Exception as e:
    bad(f"{e}\n         Is the Ollama app running? Did you run: ollama pull {config.LLM_MODEL}")

print("\n3) Teacher's voice (best first: Edge online, Piper offline, espeak-ng basic)")
import voice
try:
    voice.download_piper_voice()
except Exception as e:
    print(f"   (could not download the offline Piper voice: {e})")
for name in ["edge", "piper", "system"]:
    make, ext = voice.ENGINES[name]
    path = os.path.join(config.AUDIO_DIR, "test_" + name + ext)
    try:
        if name == "piper" and not voice.piper_ready():
            raise RuntimeError("not installed (pip install piper-tts) or voice not downloaded")
        make(f"Hello! This is the {name} voice.", path, 1.0)
        if os.path.getsize(path) < 100:
            raise RuntimeError("empty audio")
        ok(f"{name} voice works")
    except Exception as e:
        bad(f"{name} voice: {str(e)[:150]}")
print("   The app uses the first voice that works. Edge needs internet.")

print("\n4) Speakers (you should HEAR the teacher now)")
try:
    import live_audio
    print("   Sound players found:", ", ".join(live_audio.find_players()) or "none (Python sound is used)")
    pcm = None
    for name in ["edge", "piper", "system"]:          # first voice that works
        try:
            pcm = voice.get_speech("Hello! If you can hear me, the teacher's voice works.", name, 1.0, None)
            break
        except Exception:
            pass
    if pcm is None:
        bad("no voice engine works (see step 3)")
    else:
        speaker = live_audio.LiveAudio()
        speaker.hands_free = False
        speaker.play(pcm)
        ok(f"played with '{speaker.output}' ({voice.last_engine} voice).")
        print("   Did you hear it? If not: check the volume, and pick the right Output device in Settings > Sound.")
        if speaker.speaker_error:
            print("   Note:", speaker.speaker_error)
        if speaker._mic is not None:
            speaker._mic.close()
except Exception as e:
    bad(f"could not play sound: {e}\n         Linux: sudo apt install pulseaudio-utils alsa-utils libportaudio2")

print("\n   Microphone: say something (English or Urdu), then stay quiet...")
try:
    recorded = voice.record_until_silence()
    if recorded is None:
        bad("heard nothing. Check your mic, or lower SILENCE_THRESHOLD in config.py")
    else:
        ok(f"recorded {len(recorded) / config.SAMPLE_RATE:.1f} seconds")
except Exception as e:
    bad(f"{e}\n         Linux: sudo apt install libportaudio2")
    recorded = None

print("\n5) Speech to text (faster-whisper, first time downloads the model)")
try:
    voice.load_whisper()
    ok(f"whisper '{config.WHISPER_SIZE}' loaded")
    if recorded is not None:
        text, lang = voice.transcribe(recorded)
        ok(f"you said (in English): '{text}'  [language: {lang}]")
except Exception as e:
    bad(str(e))

print("\n6) OCR for picture-only slides (Tesseract)")
try:
    import pymupdf
    import slides
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 100), "Data Science Tools and Techniques", fontsize=24)
    png = doc[0].get_pixmap(dpi=config.OCR_DPI).tobytes("png")
    if not slides.ocr_available():
        bad("Tesseract not found. Run: sudo apt install tesseract-ocr  and  pip install pytesseract pillow")
    else:
        text = slides.ocr_image(png)
        if "Data" in text:
            ok(f"OCR read: '{text}'")
        else:
            bad(f"OCR read something odd: '{text}'")
except Exception as e:
    bad(str(e))

print("\nDone. If everything says [OK], run:  streamlit run app.py\n")
