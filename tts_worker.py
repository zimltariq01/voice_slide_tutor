# Runs pyttsx3 in its own small process (avoids pyttsx3 freezing inside Streamlit).
# Usage: python tts_worker.py "text" out.wav 165
import sys
import pyttsx3

text, out_path, rate = sys.argv[1], sys.argv[2], int(sys.argv[3])
engine = pyttsx3.init()
engine.setProperty("rate", rate)
engine.save_to_file(text, out_path)
engine.runAndWait()
engine.stop()
