# Live audio: the teacher speaks on your speakers while the microphone keeps listening.
# If you start talking while the teacher speaks, the teacher stops at once (like a real class).
# On Linux the voice is played with the system's own player (paplay / pw-play / aplay / ffplay),
# which always uses your normal speakers. If none works, Python plays it (sounddevice).
import collections
import os
import shutil
import subprocess
import sys
import threading
import time
import wave

import numpy as np
import sounddevice as sd

import config

MIC_BLOCK = 0.05          # the mic is checked every 50 ms
PLAY_BLOCK = 0.04         # the voice is sent to the speakers 40 ms at a time
BARGE_GRACE = 0.8        # never interrupt in the first 0.8 s of a sentence (stops false starts)
PLAYER = getattr(config, "PLAYER", "auto")   # "auto", "paplay", "pw-play", "aplay", "ffplay" or "sounddevice"
PLAYER_COMMANDS = {
    "paplay": ["paplay"],                    # PulseAudio / PipeWire (most Linux desktops)
    "pw-play": ["pw-play"],                  # PipeWire
    "aplay": ["aplay", "-q"],                # ALSA
    "ffplay": ["ffplay", "-nodisp", "-autoexit", "-loglevel", "error"],
    "afplay": ["afplay"],                    # Mac
}


def rms(x):
    return float(np.sqrt(np.mean(np.square(x)))) if len(x) else 0.0


def find_players():
    """Players that exist on this computer, best first."""
    if PLAYER == "sounddevice" or sys.platform == "win32":
        return []
    if PLAYER != "auto":
        return [PLAYER] if shutil.which(PLAYER) else []
    order = ["afplay"] if sys.platform == "darwin" else ["paplay", "pw-play", "aplay", "ffplay"]
    return [p for p in order if shutil.which(p)]


class LiveAudio:
    def __init__(self):
        self.hands_free = config.HANDS_FREE
        self.sensitivity = "Low"          # Low = only a clear voice interrupts
        self.level = 0.0                  # your loudness right now (for the meter)
        self.noise = 0.005                # loudness of the quiet room (learned)
        self.echo = 1.0                   # how much of the teacher's voice the mic hears (learned)
        self.mic_error = ""
        self.speaker_error = ""           # shown on screen if the voice cannot be played
        self.players = find_players()
        self.output = self.players[0] if self.players else "sounddevice"   # shown on screen
        self.speaking = False             # True while the teacher's voice is playing
        self.barged = threading.Event()   # set when you interrupt by talking
        self._stop = threading.Event()    # set when a button stops the teacher
        self._played = collections.deque(maxlen=40)    # (time, loudness) of what we played
        self._recent = collections.deque(maxlen=int(1.5 / MIC_BLOCK))  # last 1.5 s of mic audio
        self._rec = None                  # list of mic blocks while recording
        self._loud_for = 0.0
        self._since = 0.0                 # when the current sentence started playing
        self._mic = self._out = None
        self._out_rate = config.PLAY_RATE
        self._lock = threading.Lock()

    # ---------- Microphone (always on, in the background) ----------

    def start(self):
        """Open the microphone (once)."""
        with self._lock:
            if self._mic is None:
                try:
                    self._mic = sd.InputStream(samplerate=config.SAMPLE_RATE, channels=1, dtype="float32",
                                               blocksize=int(config.SAMPLE_RATE * MIC_BLOCK),
                                               callback=self._on_mic)
                    self._mic.start()
                    self.mic_error = ""
                except Exception as e:
                    self._mic = None
                    self.mic_error = f"Microphone not found: {e}"

    def _teacher_loudness(self):
        """Loudest thing the teacher played in the last 0.5 s (its echo may still reach the mic)."""
        now = time.time()
        return max([v for t, v in self._played if now - t < 0.5] or [0.0])

    def _on_mic(self, data, frames, t, status):
        block = data[:, 0].copy()
        self.level = level = rms(block)
        self._recent.append(block)
        if self._rec is not None:
            self._rec.append(block)
        teacher = self._teacher_loudness() if self.speaking else 0.0
        need = max(config.BARGE_IN_LEVEL[self.sensitivity], 3 * self.noise,
                   config.ECHO_MARGIN[self.sensitivity] * self.echo * teacher)
        if level > need:
            self._loud_for += MIC_BLOCK
        else:
            self._loud_for = max(0.0, self._loud_for - MIC_BLOCK / 2)
            # learn the room and the echo from moments when you are quiet
            if teacher > 0.01:
                self.echo = min(3.0, max(0.05, 0.97 * self.echo + 0.03 * level / teacher))
            elif not self.speaking:
                self.noise = min(0.02, 0.98 * self.noise + 0.02 * level)
        # interrupt only when the voice has really been playing for a moment (no false starts)
        playing_long = self.speaking and time.time() - self._since >= BARGE_GRACE and teacher > 0
        if playing_long and self.hands_free and self._loud_for >= config.BARGE_IN_SECONDS:
            self._rec = list(self._recent)[-int(1.0 / MIC_BLOCK):]  # keep the start of your words
            self.barged.set()

    # ---------- Speakers ----------

    def stop(self):
        """Stop the teacher's voice (or the listening) now, because a button was pressed."""
        self._stop.set()

    def clear_stop(self):
        self._stop.clear()

    def play(self, pcm, gap=config.SENTENCE_GAP):
        """Play one sentence. Returns 'done', 'barge' (you started talking) or 'stopped' (button)."""
        self.start()
        pcm = pcm.astype(np.float32)
        self.barged.clear()
        while self.players:
            result = self._play_with_player(self.players[0], pcm)
            if result is not None:
                return result
            self.players.pop(0)          # this player does not work here: try the next one
        self.output = "sounddevice"
        return self._play_with_sounddevice(np.concatenate([pcm, np.zeros(int(gap * config.PLAY_RATE), np.float32)]))

    def _play_with_player(self, name, pcm):
        """Play with a system player. Returns None if the player does not work on this computer."""
        os.makedirs(config.AUDIO_DIR, exist_ok=True)
        path = os.path.join(config.AUDIO_DIR, f"_now_playing_{threading.get_ident()}.wav")
        with wave.open(path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(config.PLAY_RATE)
            w.writeframes((np.clip(pcm, -1, 1) * 32767).astype(np.int16).tobytes())
        seconds = len(pcm) / config.PLAY_RATE
        step = int(PLAY_BLOCK * config.PLAY_RATE)
        try:
            proc = subprocess.Popen(PLAYER_COMMANDS[name] + [path], stdout=subprocess.DEVNULL,
                                    stderr=subprocess.PIPE)
        except Exception as e:
            self.speaker_error = f"{name}: {e}"
            return None
        start, result = time.time(), "done"
        self._loud_for, self._since = 0.0, time.time()
        self.speaking = True
        try:
            while proc.poll() is None:
                if self._stop.is_set():
                    result = "stopped"
                    break
                if self.barged.is_set():
                    result = "barge"
                    break
                i = int((time.time() - start) * config.PLAY_RATE)
                self._played.append((time.time(), rms(pcm[i:i + step])))
                if time.time() - start > seconds + 5:
                    break                # safety: never wait forever
                time.sleep(0.03)
            if proc.poll() is None:
                proc.kill()              # stop the voice now
            proc.wait()
        finally:
            self.speaking = False
        if result == "done" and proc.returncode != 0:
            err = proc.stderr.read().decode(errors="ignore").strip()[-200:]
            self.speaker_error = f"{name} could not play sound: {err or 'error ' + str(proc.returncode)}"
            return None
        self.output, self.speaker_error = name, ""
        return result

    def _play_with_sounddevice(self, pcm):
        if self._out is None:
            try:
                self._out = sd.OutputStream(samplerate=config.PLAY_RATE, channels=1, dtype="float32")
            except Exception:
                # the sound card does not like 24 kHz: use its own rate and resample
                self._out_rate = int(sd.query_devices(kind="output")["default_samplerate"])
                self._out = sd.OutputStream(samplerate=self._out_rate, channels=1, dtype="float32")
            self._out.start()
        if self._out_rate != config.PLAY_RATE:
            n = int(len(pcm) * self._out_rate / config.PLAY_RATE)
            pcm = np.interp(np.linspace(0, len(pcm) - 1, n), np.arange(len(pcm)), pcm).astype(np.float32)
        step = int(PLAY_BLOCK * self._out_rate)
        self._loud_for, self._since = 0.0, time.time()
        self.speaking = True
        result = "done"
        try:
            for i in range(0, len(pcm), step):
                if self._stop.is_set():
                    result = "stopped"
                    break
                if self.barged.is_set():
                    result = "barge"
                    break
                chunk = pcm[i:i + step]
                self._played.append((time.time(), rms(chunk)))
                self._out.write(chunk)
            if result != "done":
                self._out.abort()       # drop what is still in the speaker buffer = silence now
                self._out.start()
        finally:
            self.speaking = False
        return result

    # ---------- Listening ----------

    def record(self, already_started=False, wait=config.WAIT_FOR_SPEECH_SECONDS):
        """Record your words until you are quiet. Returns 16 kHz audio, or None if nothing was said.
        already_started=True keeps the words that interrupted the teacher."""
        self.start()
        if self._mic is None:
            raise RuntimeError(self.mic_error or "Microphone not available")
        if not already_started or self._rec is None:
            self._rec = []
        heard, quiet, waited = already_started, 0.0, 0.0
        while True:
            time.sleep(0.1)
            waited += 0.1
            if self._stop.is_set():
                break
            loud = self.level > max(config.SILENCE_THRESHOLD, 3 * self.noise)
            heard = heard or loud
            quiet = 0.0 if loud else quiet + 0.1
            if not heard and waited > wait:
                self._rec = None
                return None
            if heard and quiet >= config.SILENCE_SECONDS:
                break
            if waited >= config.MAX_RECORD_SECONDS:
                break
        blocks, self._rec = self._rec, None
        return np.concatenate(blocks) if blocks and heard else None
