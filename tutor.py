# The live lecture runs here, in a background thread. That way the teacher can talk and
# listen at the same time, and the screen stays quick. The app (app.py) only sends commands
# (start, pause, next, doubt...) and shows what is happening.
import json
import os
import queue
import threading
import time
from datetime import datetime

import config
import teacher
import voice
from live_audio import LiveAudio

FIRST_TEXT_SECONDS = getattr(config, "FIRST_TEXT_SECONDS", 35)   # then switch to the fast model
AI_TIMEOUT_SECONDS = getattr(config, "AI_TIMEOUT_SECONDS", 120)  # then show an error instead of waiting


class Tutor:
    def __init__(self):
        self.audio = LiveAudio()
        self.settings = {"lang": "English", "engine": config.VOICE_ENGINE, "speed": 1.0, "quiz_on": False}
        self.commands = queue.Queue()
        self.slides, self.file_name = [], None
        self.reset()
        threading.Thread(target=self._loop, daemon=True).start()

    def reset(self):
        self.mode = "ready" if self.slides else "upload"   # ready, explain, doubt, quiz, paused, finish
        self.idx = self.pos = 0          # slide, and sentence inside the slide (exact resume)
        self.jobs = {}                   # (slide, language) -> explanation being written
        self.chat, self.doubts, self.quiz = [], [], []
        self.revision, self.error, self.subtitle, self.notice = None, "", "", ""
        self.status = ("idle", "✅ Ready. Press ▶️ Start")
        self.continue_from, self.typed, self.barged = None, None, False
        self.announce = False            # say "Okay, now in Urdu" after a language change

    # ---------- Commands from the buttons (run by the lecture thread) ----------

    def command(self, name, arg=None):
        self.commands.put((name, arg))
        self.audio.stop()                # stop talking/listening now, so the command runs at once

    def _apply_commands(self):
        self.audio.clear_stop()
        while not self.commands.empty():
            name, arg = self.commands.get()
            busy = self.mode in ("explain", "doubt", "quiz", "paused")
            if name == "load":
                self.slides, self.file_name = arg
                self.reset()
            elif name == "restart":
                self.reset()
            elif name == "start":
                self.reset()
                self.idx, self.mode = arg, "explain"
                self._warm_up()
            elif name == "pause" and busy:
                self.mode = "paused"
                self._status("idle", "⏸️ Paused. Press ▶️ Continue")
            elif name == "resume" and self.slides:
                self.mode, self.error = "explain", ""
            elif name == "doubt" and self.mode in ("explain", "paused"):
                self.mode = "doubt"
            elif name == "ask" and self.slides:
                self.typed, self.mode = arg, "doubt"
            elif name == "goto" and self.slides:
                self.idx = min(max(arg, 0), len(self.slides) - 1)
                self.pos, self.mode, self.continue_from = 0, "explain", None
            elif name == "finish" and self.slides:
                self.mode = "finish"
            elif name == "lang":
                self._change_language(arg)
            elif name == "test" and self.mode not in ("explain", "doubt", "quiz"):
                try:
                    self._say(self._phrase("resume"))
                    self.error = ""
                except Exception as e:
                    self.error = str(e)

    def _change_language(self, lang):
        """Stop the old explanation and continue the same slide in the new language."""
        old = self.jobs.get((self.idx, self.settings["lang"]))
        for job in self.jobs.values():
            job.cancel()
        self.jobs, self.continue_from = {}, None
        if self.mode in ("explain", "paused", "doubt"):
            if old and 0 < self.pos < len(old.sentences):
                self.continue_from = old.sentences[:self.pos]   # what was already said
            self.pos = 0
        self.settings["lang"] = lang
        self.announce = self.mode in ("explain", "doubt")
        self.subtitle = ""
        self._status("thinking", f"🌐 Switching to {lang}...")
        if self.mode in ("explain", "paused"):
            self._explain_job(self.idx)  # start writing in the new language right now
        threading.Thread(target=teacher.warm_up, args=(teacher.model_for(lang),), daemon=True).start()

    # ---------- The main loop ----------

    def _loop(self):
        while True:
            try:
                self._apply_commands()
                if self.mode == "explain":
                    self._explain()
                elif self.mode == "doubt":
                    self._doubt()
                elif self.mode == "quiz":
                    self._quiz()
                elif self.mode == "finish" and self.revision is None:
                    self._finish()
                else:
                    self._prepare_ahead()    # use quiet time to get slides ready
                    time.sleep(0.1)
            except Exception as e:
                self.error = str(e)
                self.mode = "paused"
                self._status("idle", "⚠️ Problem, see below")

    # ---------- Small helpers ----------

    def _status(self, kind, text):
        self.status = (kind, text)

    def _phrase(self, key):
        return teacher.lang_info(self.settings["lang"])[key]

    def _voice(self):
        return teacher.lang_info(self.settings["lang"])["voice"]

    def _interrupted(self):
        return not self.commands.empty()

    def _add_chat(self, who, text):
        self.chat.append((who, text))

    def _warm_up(self):
        """Load the AI models and the speech model now, so the first doubt is answered quickly."""
        def run():
            teacher.warm_up(teacher.MODEL)
            if teacher.ANSWER_MODEL != teacher.MODEL:
                teacher.warm_up(teacher.ANSWER_MODEL)
            try:
                voice.load_whisper(config.WHISPER_SIZE)
            except Exception:
                pass
        threading.Thread(target=run, daemon=True).start()
        try:
            self.audio.start()
        except Exception as e:
            self.error = f"Speakers not found: {e}"

    def _prefetcher(self):
        engine, speed, edge_voice = self.settings["engine"], self.settings["speed"], self._voice()
        return lambda text: voice.prefetch(text, engine, speed, edge_voice)

    def _save_progress(self):
        name = os.path.splitext(self.file_name or "lecture")[0]
        os.makedirs(config.DATA_DIR, exist_ok=True)
        with open(os.path.join(config.DATA_DIR, f"{name}_progress.json"), "w", encoding="utf-8") as f:
            json.dump({"file": self.file_name, "doubts": self.doubts, "quiz": self.quiz},
                      f, indent=2, ensure_ascii=False)

    # ---------- Speaking and listening ----------

    def _say(self, text):
        """Speak one sentence. Returns 'done', 'barge' (you started talking) or 'stopped'."""
        self._status("speaking", "🔊 Teacher speaking")
        self.subtitle = text
        pcm = voice.get_speech(text, self.settings["engine"], self.settings["speed"], self._voice())
        if self._interrupted():
            return "stopped"
        return self.audio.play(pcm)

    def _speak_job(self, job, on_each=None, start=0, too_slow=None):
        """Speak an AI answer sentence by sentence, as soon as each one is written.
        too_slow: optional function that gives a faster job if this one writes nothing for a long time."""
        j = start
        while True:
            if self._interrupted():
                return "stopped", j
            if j < len(job.sentences):
                if on_each:
                    on_each(j)
                result = self._say(job.sentences[j])
                if result != "done":
                    return result, j
                j += 1
            elif job.done:
                break
            else:
                waited = time.time() - getattr(job, "started", time.time())
                written = getattr(job, "received", 0)
                self._status("thinking", f"🤔 Thinking... {int(waited)} s ({getattr(job, 'model', '')}, "
                                         f"{written} letters written)")
                if written == 0 and too_slow and waited > FIRST_TEXT_SECONDS:
                    faster = too_slow()  # the big model is too slow here: switch to the fast one
                    if faster is not None:
                        job, too_slow = faster, None
                        continue
                if written == 0 and waited > AI_TIMEOUT_SECONDS:
                    job.cancel()
                    raise RuntimeError(f"The AI ({getattr(job, 'model', '')}) did not answer in "
                                       f"{AI_TIMEOUT_SECONDS} seconds. Check that Ollama runs (in a terminal: "
                                       "ollama ps), close other big programs, then press Continue.")
                time.sleep(0.1)
        if job.error:
            raise job.error
        return "done", j

    def _hint(self):
        """Words from the current slide help the speech model spell technical words right."""
        words = sorted(teacher.content_words(self.slides[self.idx]["text"]))[:40]
        return "A question about a Data Science lecture. Words: " + ", ".join(words)

    def _listen(self, already_started=False, wait=config.WAIT_FOR_SPEECH_SECONDS):
        self._status("listening", "🎤 Listening... speak now")
        audio = self.audio.record(already_started, wait)
        if audio is None or self._interrupted():
            return ""
        self._status("thinking", "✍️ Understanding what you said...")
        text, _ = voice.transcribe(audio, config.WHISPER_SIZE,
                                   teacher.lang_info(self.settings["lang"])["stt"], self._hint())
        return text

    def _say_and_listen(self, text, wait=config.WAIT_FOR_SPEECH_SECONDS):
        result = self._say(text)
        if result == "stopped":
            return ""
        return self._listen(already_started=result == "barge", wait=wait)

    # ---------- Getting slides ready in the background ----------

    def _explain_job(self, i):
        key = (i, self.settings["lang"])
        if key not in self.jobs:
            said = self.continue_from if i == self.idx else None
            self.jobs[key] = teacher.explain_job(self.slides, i, self.settings["lang"],
                                                 self._prefetcher(), already_said=said)
            self.jobs[key].already_said = said
            if said:
                self.continue_from = None
        return self.jobs[key]

    def _prepare_ahead(self):
        """Explain the next few slides in the background, one at a time (the AI does one job at once)."""
        if not self.slides or self.mode in ("doubt", "finish", "upload"):
            return
        for i in range(self.idx, min(len(self.slides), self.idx + 1 + config.PREPARE_AHEAD)):
            if not self._explain_job(i).done:
                return

    def ready_ahead(self):
        """How many slides from the current one are already explained (shown on screen)."""
        n = 0
        for i in range(self.idx, len(self.slides)):
            job = self.jobs.get((i, self.settings["lang"]))
            if not job or not job.done:
                break
            n += 1
        return n

    def _free_ai(self):
        """Stop preparing later slides, so your doubt gets the AI's full attention."""
        for key, job in list(self.jobs.items()):
            if key[0] != self.idx and not job.done:
                job.cancel()
                del self.jobs[key]

    def _next_slide(self):
        if self.idx + 1 < len(self.slides):
            self.idx, self.pos = self.idx + 1, 0
        else:
            self.mode = "finish"

    # ---------- Explain the slide, sentence by sentence ----------

    def _explain(self):
        i = self.idx
        job = self._explain_job(i)
        if self.announce:                # language changed: say so at once, while the AI writes
            self.announce = False
            if self._say(self._phrase("switch")) != "done":
                return

        def remember(j):
            self.pos = j                 # exact sentence, so a doubt can resume here
            self._prepare_ahead()

        def too_slow():
            """Nothing written yet: the bigger model is too slow on this laptop. Use the fast one."""
            fast = teacher.MODEL
            if job.model == fast or getattr(job, "received", 1) > 0:
                return None
            job.cancel()
            teacher.TOO_SLOW = True      # from now on, every language uses the fast model
            self.notice = (f"{job.model} was too slow on this laptop, so the teacher now uses {fast} "
                           "for all languages (quicker, simpler sentences).")
            said = getattr(job, "already_said", None)
            new = teacher.explain_job(self.slides, i, self.settings["lang"], self._prefetcher(),
                                      already_said=said, model=fast)
            self.jobs[(i, self.settings["lang"])] = new
            return new

        result, j = self._speak_job(job, remember, self.pos, too_slow)
        if result == "barge":            # you started talking: stop and listen
            self.barged, self.mode = True, "doubt"
            return
        if result == "stopped":
            return
        self.pos = j
        if self.settings["quiz_on"] and len(self.slides[i]["text"].split()) >= config.MIN_WORDS_FOR_QUIZ:
            self.mode = "quiz"
        else:
            self._next_slide()

    # ---------- Doubt: listen -> answer from the slides -> "Is it clear?" -> resume ----------

    def _doubt(self):
        self._free_ai()
        self.announce = False
        barged, self.barged = self.barged, False
        if self.typed:
            question, self.typed = self.typed, None
        elif barged:
            question = self._listen(already_started=True)
            if not question:             # only a noise or a cough: carry on teaching
                self.mode = "explain"
                return
            if teacher.just_attention(question):   # "excuse me", "sir...": now ask
                question = self._say_and_listen(self._phrase("ask"))
        else:
            question = self._say_and_listen(self._phrase("ask"))
        for _ in range(3):  # up to 3 follow-up questions
            if not question or self._interrupted():
                break
            self._add_chat("You", question)
            self._status("thinking", "🔎 Looking in your slides...")
            job = teacher.answer_job(question, self.slides, self.idx, self.settings["lang"], self._prefetcher())
            result, _ = self._speak_job(job)
            if job.text():
                self._add_chat("Teacher", job.text())
                self.doubts.append({"slide": self.idx + 1, "question": question, "answer": job.text(),
                                    "time": datetime.now().strftime("%H:%M")})
                self._save_progress()
            if result == "stopped":
                return
            if result == "barge":        # you interrupted the answer with a new question
                question = self._listen(already_started=True)
                continue
            reply = self._say_and_listen(self._phrase("clear"), wait=6)
            if reply:
                self._add_chat("You", reply)
            if not reply or teacher.is_clear(reply):
                break
            question = reply             # not clear: the reply is a follow-up doubt
        if self._interrupted():
            return
        self._say(self._phrase("resume"))
        self.mode = "explain"            # self.pos still points to the interrupted sentence

    # ---------- Optional quick question after a slide ----------

    def _quiz(self):
        i = self.idx
        job = teacher.quiz_job(self.slides[i], self.settings["lang"])
        while not job.done:
            if self._interrupted():
                job.cancel()
                return
            self._status("thinking", "🤔 Preparing a quick question...")
            time.sleep(0.1)
        if job.error:
            raise job.error
        question = job.text()
        self._add_chat("Teacher", "Quick question: " + question)
        answer = self._say_and_listen(self._phrase("quiz") + " " + question)
        if self._interrupted():
            return
        self._add_chat("You", answer or "(no answer)")
        self._status("thinking", "🤔 Checking your answer...")
        result, feedback = teacher.check_answer(question, answer, self.slides[i], self.settings["lang"])
        self._add_chat("Teacher", feedback)
        self._say(feedback)
        self.quiz.append({"slide": i + 1, "question": question, "answer": answer,
                          "result": result, "feedback": feedback})
        self._save_progress()
        if self.mode == "quiz":
            self.mode = "explain"
            self._next_slide()

    # ---------- Revision sheet ----------

    def _finish(self):
        self._status("thinking", "📝 Making your revision sheet...")
        lang = self.settings["lang"]
        lines = [f"# Revision Sheet: {self.file_name}",
                 f"*Data Science Tools and Techniques · {datetime.now():%d %B %Y}*", "",
                 "## Key points to remember", teacher.key_points(self.slides, self.doubts, lang), "",
                 "## My doubts and answers"]
        if self.doubts:
            for n, d in enumerate(self.doubts, 1):
                lines += [f"**{n}. (Slide {d['slide']}) {d['question']}**", d["answer"], ""]
        else:
            lines.append("No doubts asked.")
        lines += ["", "## Quick-question review"]
        marks = {"correct": "✅", "partly": "🟡", "wrong": "❌"}
        for q in self.quiz:
            lines += [f"- {marks.get(q['result'], '•')} **Slide {q['slide']}:** {q['question']}",
                      f"  - My answer: {q['answer'] or '(no answer)'}",
                      f"  - Feedback: {q['feedback']}"]
        if not self.quiz:
            lines.append("No questions answered.")
        weak = sorted({d["slide"] for d in self.doubts} |
                      {q["slide"] for q in self.quiz if q["result"] != "correct"})
        lines += ["", "## Slides to revise again",
                  ", ".join(f"Slide {n}" for n in weak) if weak else "None. Great work!"]
        self.revision = "\n".join(lines)
        name = os.path.splitext(self.file_name or "lecture")[0]
        with open(os.path.join(config.DATA_DIR, f"{name}_revision_sheet.md"), "w", encoding="utf-8") as f:
            f.write(self.revision)
        self._say(self._phrase("end"))
        self._status("done", "🏁 Lecture finished")
