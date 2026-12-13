# The AI teacher: all prompts to the local Ollama model live here.
import hashlib
import json
import os
import re
import threading
import time

import ollama

import config
import online

MODEL = config.LLM_MODEL          # explains the slides (the app picks the fast one in Fast mode)
ANSWER_MODEL = config.LLM_MODEL   # answers your doubts (the careful one, if installed)
LANG_MODEL = config.LLM_MODEL     # explains in Urdu, Hindi, Arabic... (small models write these badly)
TOO_SLOW = False                  # True when the bigger model was too slow here: use the fast one for all
PROMPT_VERSION = "v6"             # change this to throw away saved explanations

# sentence ends in English, Urdu (۔), Hindi (।), Arabic (؟) and Chinese (。)
SENTENCE_END = r"[.!?۔।؟。]"
NOT_IN_SLIDES = "NOT_IN_SLIDES"
CHINESE = r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]"   # small Qwen models sometimes drift into Chinese


def lang_info(lang):
    return config.LANGUAGES.get(lang, config.LANGUAGES["English"])


def model_for(lang):
    """Fast small model only for English; other languages need the bigger one."""
    return MODEL if (lang == "English" or TOO_SLOW) else LANG_MODEL


def style(lang):
    """How the teacher talks: like a friendly live teacher, in the chosen language."""
    return ("You are a warm, friendly teacher for the Master's course 'Data Science Tools and "
            "Techniques', teaching one student live. Talk naturally, like in a real classroom: "
            "use 'you' and 'we', short clear sentences, smooth transitions. Never say 'this slide "
            "says' and never read the slide word by word. "
            "STRICT RULE: use only facts that are written in the slide text you are given. Do not "
            "add numbers, names, dates, tools, formulas or examples that are not in it. If a part "
            "of the slide text is broken or unclear, skip it. "
            f"LANGUAGE: always reply ONLY in {lang_info(lang)['write']}. Think and talk like a native "
            "speaker; do not translate word by word from English. Your words are read aloud, so never "
            "use markdown, bullet points, emojis, tables, symbols or code blocks.")


def _options(temperature, max_tokens=None):
    return {"temperature": temperature, "num_ctx": config.NUM_CTX,
            "num_predict": max_tokens or config.MAX_TOKENS}


def chat_stream(prompt, system, temperature, max_tokens, model, used):
    """Yield the AI's reply piece by piece. Online AI first (if you added a key), else Ollama.
    used: a list; the name of the AI that really answered is put in it."""
    messages = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
    if online.active():
        got = False
        try:
            for piece in online.stream(messages, temperature, max_tokens * 2):
                if not got:
                    used.append(online.label())
                got = True
                yield piece
            return
        except Exception:
            if got:
                return               # half an answer is still useful: keep it
    used.append(model)               # offline: the local Ollama model
    for chunk in ollama.chat(model=model, keep_alive=config.KEEP_ALIVE, stream=True,
                             options=_options(temperature, max_tokens), messages=messages):
        yield chunk["message"]["content"]


def tokens_for(lang):
    """Urdu, Hindi and Arabic need about 2-3x more tokens for the same sentence."""
    return config.MAX_TOKENS if lang in ("English", "Spanish", "French", "Roman Urdu") else config.MAX_TOKENS_NON_LATIN


def ask(prompt, system, temperature=0.2, max_tokens=None, model=None):
    """Send one prompt and return the whole reply text."""
    return "".join(chat_stream(prompt, system, temperature, max_tokens or config.MAX_TOKENS,
                               model or MODEL, [])).strip()


def installed_models():
    """Names of the Ollama models on this laptop."""
    names = []
    try:
        for m in ollama.list()["models"]:
            for key in ("model", "name"):
                try:
                    if m[key]:
                        names.append(m[key])
                        break
                except Exception:
                    pass
    except Exception:
        pass
    return names


def warm_up(model):
    """Load a model into memory now, so the first real answer is quick."""
    if online.active():
        return                   # the online AI is used: keep the laptop's memory free
    try:
        ollama.generate(model=model, prompt="", keep_alive=config.KEEP_ALIVE)
    except Exception:
        pass


class SentenceJob:
    """Asks Ollama in the background and collects the reply sentence by sentence,
    so the teacher can start speaking the first sentence while the rest is still being written."""

    def __init__(self, prompt, system, temperature=0.2, on_sentence=None, model=None,
                 save_to=None, replace_not_in_slides="", max_tokens=None):
        self.sentences, self.done, self.error, self.cancelled = [], False, None, False
        self.on_sentence, self.save_to = on_sentence, save_to
        self.replace = replace_not_in_slides
        self.model, self.started, self.received = model or MODEL, time.time(), 0   # for the progress shown
        self.max_tokens = max_tokens or config.MAX_TOKENS
        if online.active():
            self.model = online.label()  # shown on screen while it writes
        threading.Thread(target=self._run, args=(prompt, system, temperature, model or MODEL),
                         daemon=True).start()

    def cancel(self):
        """Stop writing (e.g. language changed). Frees the AI for the next job."""
        self.cancelled = True

    def _add(self, text):
        text = clean_for_speech(text)
        if self.replace and NOT_IN_SLIDES in text.upper().replace(" ", "_"):
            if any(self.replace == s for s in self.sentences):
                return
            text = self.replace          # "Sorry, that is not covered in these slides..."
        if re.search(CHINESE, text):
            return                       # drift into another language: skip that sentence
        if text and not self.cancelled and re.search(r"\w", text):
            self.sentences.append(text)
            if self.on_sentence:
                self.on_sentence(text)   # start making its audio right away

    def _run(self, prompt, system, temperature, model):
        try:
            buf, used = "", []
            wanted = self.model
            for piece in chat_stream(prompt, system, temperature, self.max_tokens, model, used):
                if self.cancelled:
                    break                 # closing the stream stops the AI too
                self.model = used[0] if used else self.model
                buf += piece
                self.received += len(piece)
                while True:               # a sentence is ready at . ! ? ۔ । ؟ + space
                    m = re.search(SENTENCE_END + r"(\s+)", buf)
                    if not m:
                        break
                    self._add(buf[:m.start() + 1])
                    buf = buf[m.end():]
                if len(buf) > 160:        # very long sentence: speak it in parts (at a comma or space)
                    cut = max(buf.rfind("،", 0, 160), buf.rfind(",", 0, 160), buf.rfind(" ", 0, 160))
                    if cut > 40:
                        self._add(buf[:cut + 1])
                        buf = buf[cut + 1:]
            self._add(buf)
            if self.save_to and not self.cancelled and self.sentences and self.model == wanted:
                os.makedirs(os.path.dirname(self.save_to), exist_ok=True)
                with open(self.save_to, "w", encoding="utf-8") as f:
                    json.dump(self.sentences, f, ensure_ascii=False)
        except Exception as e:
            self.error = e
        finally:
            self.done = True

    def text(self):
        return " ".join(self.sentences)


class FixedJob(SentenceJob):
    """A job that is already finished, for fixed or saved text (no AI needed)."""

    def __init__(self, sentences, on_sentence=None):
        self.sentences, self.done, self.error, self.cancelled = list(sentences), True, None, False
        for s in self.sentences:
            if on_sentence:
                on_sentence(s)


def clean_for_speech(text):
    """Remove markdown symbols the model may still add."""
    text = re.sub(r"[*#_`>|]+", "", text)
    text = re.sub(r"^\s*[-•]\s*", "", text, flags=re.M)
    return re.sub(r"\s+", " ", text).strip()


def split_sentences(text):
    """Split text into sentences, so we can stop and resume at the exact sentence."""
    parts = re.split(r"(?<=" + SENTENCE_END + r")\s+", clean_for_speech(text))
    return [p for p in parts if p.strip()]


def clean_slide_text(text):
    """Drop OCR rubbish lines (like '~~ |} ;:'), which make the AI invent things."""
    keep = []
    for line in text.splitlines():
        line = line.strip()
        letters = len(re.findall(r"[^\W\d_]", line))
        if letters >= 2 and letters >= 0.5 * len(line.replace(" ", "")):
            keep.append(line)
    return "\n".join(keep)


def slide_text(slide):
    return clean_slide_text(slide["text"])[:config.MAX_SLIDE_CHARS]


# ---------- Explain a slide ----------

def _lesson_file(slide, lang, extra="", model=None):
    brain = online.label() or model or model_for(lang)   # explanations of each AI are kept apart
    key = hashlib.md5(f"{PROMPT_VERSION}|{brain}|{lang}|{extra}|{slide['text']}".encode("utf-8")).hexdigest()
    return os.path.join(config.LESSON_DIR, key + ".json")


def explain_job(slides, i, lang, on_sentence=None, already_said=None, model=None):
    slide, total = slides[i], len(slides)
    text = slide_text(slide)
    if len(text.split()) < 3:  # even OCR found (almost) nothing
        return FixedJob([f"Slide {i + 1}: please take a moment to look at this picture."], on_sentence)
    save_to = None
    if already_said:   # language was changed in the middle of this slide
        task = ("You were explaining this slide and already said (maybe in another language): "
                f"\"{' '.join(already_said)}\". Continue from there without repeating it, "
                "in 1 to 3 short sentences.")
    else:
        save_to = _lesson_file(slide, lang, "first" if i == 0 else "", model)
        if os.path.exists(save_to):   # explained before: reuse it, no waiting
            try:
                with open(save_to, encoding="utf-8") as f:
                    return FixedJob(json.load(f), on_sentence)
            except Exception:
                pass
        if i == 0:
            task = "This is the first slide. Say a short, warm hello, then explain it in 2 to 4 short sentences."
        else:
            task = (f"We just finished the slide about '{slides[i - 1]['title']}'. Move on naturally "
                    f"and explain slide {i + 1} of {total} in 2 to 4 short sentences, under 70 words.")
    prompt = f"{task}\n\nSLIDE TEXT:\n{text}"
    return SentenceJob(prompt, style(lang), config.EXPLAIN_TEMPERATURE, on_sentence,
                       model=model or model_for(lang), save_to=save_to, max_tokens=tokens_for(lang))


# ---------- Answer a doubt from the slides only ----------

STOP_WORDS = set("""what which who whom whose when where why how is are was were be been am do does did
the a an and or but if of to in on at by for with from about into than then this that these those it its
can could would should will shall may might must you your yours me my mine we our us they them their he she
his her please explain tell meaning mean means say said again slide slides sir madam teacher there here
not no yes okay ok also just like very much more some any all excuse wait hello sorry stop minute
second one hmm umm actually miss mam have ask want question doubt""".split())


def content_words(text):
    return {w for w in re.findall(r"[a-z]{3,}", text.lower()) if w not in STOP_WORDS}


def _matches(word, words):
    """Same word, or the same first 5 letters (regression / regressions)."""
    return any(word == w or (len(word) >= 5 and w.startswith(word[:5])) for w in words)


def find_relevant_slides(question, slides, current, k=3):
    """Keyword search: the current slide plus the k slides that share most words with the question."""
    words = content_words(question)
    slide_words = [content_words(s["text"]) for s in slides]
    def score(n):
        return sum(_matches(w, slide_words[n]) for w in words)
    others = sorted((n for n in range(len(slides)) if n != current), key=score, reverse=True)
    picked = sorted([current] + [n for n in others[:k] if score(n) > 0])
    covered = not words or any(score(n) > 0 for n in range(len(slides)))
    return picked, covered


def answer_job(question, slides, current, lang, on_sentence=None):
    picked, covered = find_relevant_slides(question, slides, current)
    words = content_words(question)
    if not covered and len(words) >= 2:   # none of your key words is anywhere in the slides
        return FixedJob([lang_info(lang)["not_covered"]], on_sentence)
    context = "\n\n".join(f"[Slide {n + 1}]\n{slide_text(slides[n])}" for n in picked)
    prompt = ("The student stopped you with a doubt. Answer it using ONLY the slide text below. "
              f"If the slide text does not contain the answer, reply with only the word {NOT_IN_SLIDES}. "
              "Never guess and never use outside knowledge. Use 2 to 4 short sentences, and say "
              "which slide it is from.\n\n"
              f"SLIDES:\n{context}\n\nSTUDENT'S DOUBT: {question}")
    return SentenceJob(prompt, style(lang), config.ANSWER_TEMPERATURE, on_sentence,
                       model=ANSWER_MODEL, replace_not_in_slides=lang_info(lang)["not_covered"],
                       max_tokens=tokens_for(lang))


CLEAR_WORDS = ["ok", "okay", "clear", "continue", "yes", "yeah", "got it", "understood",
               "understand", "go on", "go ahead", "fine", "next", "sure", "alright", "right",
               "theek", "thik", "haan", "ji", "samajh"]
NOT_CLEAR_WORDS = ["not", "no", "don't", "didn't", "confus", "again", "nahi", "nahin"]


def is_clear(reply):
    """True if the student says okay / clear / continue (and not 'not clear')."""
    r = reply.lower()
    if any(re.search(rf"\b{w}", r) for w in NOT_CLEAR_WORDS):
        return False
    return any(re.search(rf"\b{w}\b", r) for w in CLEAR_WORDS)


def just_attention(question):
    """'Excuse me', 'sir', 'wait': you only want the teacher's attention, the question comes next."""
    return len(content_words(question)) == 0 and len(question.split()) <= 4


# ---------- Optional quick question after a slide ----------

def quiz_job(slide, lang):
    prompt = ("Ask the student ONE short, friendly question (one sentence) about this slide. "
              "The answer must be in the slide text. Reply with the question only.\n\n"
              f"SLIDE TEXT:\n{slide_text(slide)}")
    return SentenceJob(prompt, style(lang), temperature=0.3, model=model_for(lang))


def check_answer(question, answer, slide, lang):
    """Returns (result, spoken_feedback). result is 'correct', 'partly' or 'wrong'."""
    prompt = ("You asked the student a question. Check their spoken answer (it came from speech "
              "recognition, so ignore small word mistakes). Use only the slide text.\n"
              "First line, in English: RESULT: correct, partly, or wrong.\n"
              "Second line: 1 or 2 short, encouraging sentences. If not fully correct, give the "
              "right answer simply.\n\n"
              f"SLIDE TEXT:\n{slide_text(slide)}\n\nQUESTION: {question}\n"
              f"STUDENT ANSWER: {answer or '(the student did not answer)'}")
    reply = ask(prompt, style(lang), temperature=0.1, model=ANSWER_MODEL, max_tokens=tokens_for(lang))
    m = re.search(r"RESULT:\s*(correct|partly|wrong)", reply, re.I)
    result = m.group(1).lower() if m else "unknown"
    feedback = re.sub(r"RESULT:\s*\w+", "", reply, flags=re.I)
    return result, clean_for_speech(feedback)


# ---------- Revision sheet ----------

def key_points(slides, doubts, lang):
    """Short revision bullet points (markdown is fine here)."""
    outline = "\n".join(f"Slide {n + 1}: {slide_text(s)[:300]}" for n, s in enumerate(slides))[:8000]
    asked = "\n".join(f"- {d['question']}" for d in doubts) or "(none)"
    prompt = ("Write 6 to 10 short bullet points a student should remember from this lecture, "
              "using only facts from the slides. Focus extra on the student's doubts. "
              f"Write in {lang_info(lang)['write']}. Use markdown bullets '- ' only, no intro text.\n\n"
              f"SLIDES:\n{outline}\n\nSTUDENT'S DOUBTS:\n{asked}")
    return ask(prompt, "You write clear, short revision notes for students. Use only the given slides.",
               max_tokens=500, model=ANSWER_MODEL)
