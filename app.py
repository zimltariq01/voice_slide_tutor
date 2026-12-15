# Voice Slide Tutor - the screen.  Start with:  bash run.sh   (or: streamlit run app.py)
# The lecture itself runs in tutor.py; this file shows it and sends your button presses.
import html
import os

import streamlit as st
import streamlit.components.v1 as components

import config
import online
import slides as slide_reader
import teacher
import tutor
import voice

st.set_page_config(page_title="Voice Slide Tutor", page_icon="🎓", layout="wide")
os.makedirs(config.DATA_DIR, exist_ok=True)
audio = st.audio_input("Speak your question")
if audio:
    data = audio.read()  # WAV bytes, pass to your speech-to-text
# ---------- Colours and big buttons ----------
CSS = """
.block-container {padding-top: 1.5rem;}
.hero {background: linear-gradient(90deg, #6a11cb, #2575fc); color: white;
       padding: 14px 24px; border-radius: 16px; margin-bottom: 12px;}
.hero h1 {color: white; margin: 0; font-size: 1.9rem; padding: 0;}
.hero p {margin: 0; opacity: .9;}
div.stButton > button {min-height: 3.3rem; font-size: 1.1rem; font-weight: 700;
                       border-radius: 14px; width: 100%;}
div.stButton > button[kind="primary"] {background: #e63946; border-color: #e63946; color: white;}
.status {display: inline-flex; align-items: center; gap: .6rem; padding: .6rem 1.2rem;
         border-radius: 999px; font-weight: 800; font-size: 1.15rem; color: white; margin-bottom: 8px;}
.status .dot {width: 13px; height: 13px; border-radius: 50%; background: white;
              animation: pulse 1s infinite;}
.speaking {background: #2a9d8f;} .listening {background: #e63946;} .thinking {background: #f4a261;}
.idle {background: #8d99ae;} .done {background: #6a11cb;}
@keyframes pulse {0% {transform: scale(.6); opacity: .5;} 50% {transform: scale(1.2); opacity: 1;}
                  100% {transform: scale(.6); opacity: .5;}}
.subtitle {background: #fff8e1; border-left: 7px solid #f4a261; padding: 16px 18px; border-radius: 14px;
           font-size: 1.3rem; line-height: 1.55; min-height: 6rem; color: #222;}
"""
STYLE = "style"
st.markdown(f"<{STYLE}>{CSS}</{STYLE}>", unsafe_allow_html=True)

# ---------- Spacebar = Doubt button (tiny JavaScript helper) ----------
SPACE_KEY_JS = """
const doc = window.parent.document;
if (!doc.doubtKeyAdded) {
  doc.doubtKeyAdded = true;
  doc.addEventListener('keydown', (e) => {
    const tag = (e.target.tagName || '').toUpperCase();
    if (e.code !== 'Space' || tag === 'INPUT' || tag === 'TEXTAREA') return;
    const btn = [...doc.querySelectorAll('button')].find(b => b.innerText.includes('Doubt'));
    if (btn && !btn.disabled) { e.preventDefault(); e.stopPropagation(); btn.click(); }
  }, true);
}"""
TAG = "script"
components.html(f"<{TAG}>{SPACE_KEY_JS}</{TAG}>", height=0)


@st.cache_resource
def get_tutor():
    """One live teacher for the whole app (it keeps running in the background)."""
    return tutor.Tutor()


@st.cache_data(ttl=30)
def installed_models():
    return teacher.installed_models()


T = get_tutor()
S = st.session_state

# ---------- Sidebar: upload + settings ----------
with st.sidebar:
    st.header("📂 Lecture slides")
    upload = st.file_uploader("Upload PDF or PPTX", type=["pdf", "pptx"])
    if upload and upload.name != T.file_name:
        bar = st.progress(0.0, text="Reading slides...")
        def show(done, total):
            bar.progress(done / total, text=f"Reading slide {done} of {total} (OCR on picture slides)...")
        new_slides = slide_reader.load_slides(upload.name, upload.getvalue(), show)
        bar.empty()
        T.command("load", (new_slides, upload.name))
        T.slides, T.file_name = new_slides, upload.name    # show them right away
        if not slide_reader.ocr_available() and any(len(s["text"].split()) < 8 for s in new_slides):
            st.warning("Some slides are pictures. Install OCR: sudo apt install tesseract-ocr")
    if T.slides and T.mode == "ready":
        S.start_at = st.number_input("Start from slide", 1, len(T.slides), 1)

    st.header("⚙️ Settings")
    engine = st.selectbox("Teacher's voice", ["edge", "auto", "piper", "system"],
                          format_func={"auto": "Best available (auto)", "edge": "Natural, online (Edge)",
                                       "piper": "Clear, offline (Piper, English only)",
                                       "system": "Basic (espeak-ng)"}.get)
    speed = st.slider("Speaking speed", 0.7, 1.4, 1.0, 0.05)
    T.settings.update(engine=engine, speed=speed)
    T.audio.hands_free = st.toggle("🗣️ Hands-free: just start talking to ask", value=config.HANDS_FREE,
                                   help="The teacher stops as soon as you speak. Works best with earphones.")
    if T.audio.hands_free:
        T.audio.sensitivity = st.select_slider("Interrupt sensitivity", ["Low", "Medium", "High"], "Low",
                                               help="If the teacher stops by itself, choose Low. "
                                                    "If it does not hear you, choose High.")
    T.settings["quiz_on"] = st.toggle("📝 Quick question after each slide", value=False)

    st.header("🧠 AI brain")
    if "online_saved" not in S:
        S.online_saved = online.saved()
    prov, saved_key = S.online_saved
    names = ["offline", "gemini", "groq"]
    if "brain" not in S:              # first time: start with what was saved last time
        S.brain = prov if saved_key and prov in names else "offline"
    brain = st.radio("Who prepares the lecture?", names, key="brain",
                     format_func={"offline": "Offline: Ollama on this laptop",
                                  "gemini": "Online: Google Gemini (free key, best Urdu)",
                                  "groq": "Online: Groq (free key, very fast)"}.get)
    if brain == "offline":
        online.setup("", "")
        if prov != "offline" and saved_key:
            online.save("offline", saved_key)
            S.online_saved = ("offline", saved_key)
    else:
        new_key = st.text_input(f"Paste your free {online.PROVIDERS[brain]['name']} API key",
                                value=saved_key if prov in (brain, "offline") else "", type="password")
        if new_key and (brain, new_key) != (prov, saved_key):
            online.save(brain, new_key)          # kept on this laptop, in data/online_key.json
            S.online_saved = (brain, new_key)
        if online.setup(brain, new_key):
            st.success(f"✅ Online AI ready: {online.model}")
        elif not new_key:
            st.caption("Get a free key: [Gemini](https://aistudio.google.com/apikey) · "
                       "[Groq](https://console.groq.com/keys). Your slide text is sent to that service.")
        else:
            st.error(online.last_error or "Online AI not available. The offline AI is used.")

    models = installed_models()
    fast = st.toggle("⚡ Fast mode (smaller AI explains English slides)", value=True,
                     help=f"English slides: {config.FAST_LLM_MODEL}. Other languages and all doubts use "
                          "the bigger model, because the small one writes them badly.")
    fast_ready = config.FAST_LLM_MODEL in models
    careful_ready = config.LLM_MODEL in models
    if fast and not fast_ready:
        st.caption(f"Fast model not downloaded yet. Run: `ollama pull {config.FAST_LLM_MODEL}`")
    teacher.MODEL = config.FAST_LLM_MODEL if (fast and fast_ready) or not careful_ready else config.LLM_MODEL
    teacher.ANSWER_MODEL = config.LLM_MODEL if careful_ready else teacher.MODEL
    teacher.LANG_MODEL = config.NON_ENGLISH_MODEL if config.NON_ENGLISH_MODEL in models else teacher.ANSWER_MODEL
    if T.settings["lang"] != "English" and not online.active():
        st.caption(f"🌐 {T.settings['lang']} uses **{teacher.LANG_MODEL}**. Small local models make some "
                   "grammar mistakes outside English; the voice itself is a native speaker.")

    st.button("🔊 Test voice", on_click=T.command, args=("test",))

    if T.slides:
        st.divider()
        st.button("🔄 Restart lecture", on_click=T.command, args=("restart",))

# ---------- Header ----------
st.markdown('<div class="hero"><h1>🎓 Voice Slide Tutor</h1>'
            '<p>Data Science Tools and Techniques · just start talking (or press <b>Space</b>) to ask a doubt</p></div>',
            unsafe_allow_html=True)

if not T.slides:
    st.info("👈 Upload your lecture slides (PDF or PPTX) in the sidebar to begin.")
    st.stop()

STATUS_CSS = {"speaking": "speaking", "listening": "listening", "thinking": "thinking",
              "idle": "idle", "done": "done"}


def pick_language():
    T.command("lang", S.lang_pick)


@st.fragment(run_every=0.5)
def live_view():
    """This part refreshes twice a second, showing what the teacher is doing right now."""
    mode, n = T.mode, len(T.slides)
    c1, c2, c3, c4, c5 = st.columns([1.2, 1.6, 1, 1, 1.2])
    with c1:
        if mode == "ready":
            st.button("▶️ Start", on_click=T.command, args=("start", S.get("start_at", 1) - 1))
        elif mode == "paused":
            st.button("▶️ Continue", on_click=T.command, args=("resume",))
        elif mode == "finish":
            st.button("🔄 Restart", on_click=T.command, args=("restart",))
        else:
            st.button("⏸️ Pause", on_click=T.command, args=("pause",))
    c2.button("✋ Doubt (Space)", type="primary", on_click=T.command, args=("doubt",),
              disabled=mode not in ("explain", "paused"))
    c3.button("⏮️ Previous", on_click=T.command, args=("goto", T.idx - 1), disabled=T.idx == 0)
    c4.button("⏭️ Next", on_click=T.command, args=("goto", T.idx + 1), disabled=T.idx >= n - 1)
    c5.button("🏁 Finish", on_click=T.command, args=("finish",), disabled=mode == "finish")

    ahead = T.ready_ahead()
    st.progress((T.idx + 1) / n, text=f"📑 Slide {T.idx + 1} of {n}   ·   📚 {ahead} slide(s) ready ahead")

    left, right = st.columns([3, 2])
    with left:
        slide = T.slides[T.idx]
        if slide["image"]:
            try:
                st.image(slide["image"], width="stretch")          # newer Streamlit
            except Exception:
                st.image(slide["image"], use_container_width=True) # older Streamlit
        else:  # PPTX without LibreOffice: show the text instead of a picture
            with st.container(border=True):
                st.subheader(slide["title"])
                st.text(slide["text"])
        with st.expander("📝 Text found on this slide (including text inside images)"):
            st.text(slide["text"] or "No text found.")

    with right:
        if "lang_pick" not in S:
            S.lang_pick = T.settings["lang"]
        st.selectbox("🌐 Teaching language (change any time)", list(config.LANGUAGES),
                     key="lang_pick", on_change=pick_language)
        kind, text = T.status
        st.markdown(f'<div class="status {STATUS_CSS.get(kind, "idle")}"><span class="dot"></span>'
                    f'{html.escape(text)}</div>', unsafe_allow_html=True)
        st.markdown(f'<div class="subtitle">{html.escape(T.subtitle or "Press ▶️ Start when you are ready.")}</div>',
                    unsafe_allow_html=True)
        st.progress(min(1.0, T.audio.level * 12), text="🎙️ Your microphone")
        in_use = {"edge": f"Edge ({T._voice()}), online", "piper": "Piper, offline",
                  "system": "espeak-ng (robotic)"}.get(voice.last_engine, "not used yet")
        st.caption(f"🔊 Voice: **{in_use}**   ·   🔈 Played with: **{T.audio.output}**")
        for problem in (voice.last_error, T.audio.speaker_error, T.audio.mic_error, online.last_error):
            if problem:
                st.error(problem)
        if T.notice:
            st.info(T.notice)
        if T.error:
            st.error(f"Something went wrong: {T.error}\n\nIs Ollama running? Is the microphone connected? "
                     "Fix it, then press Continue.")
        st.markdown("**💬 Doubts and questions**")
        with st.container(height=300):
            chat = list(T.chat)
            if not chat:
                st.caption("Your doubts and the teacher's answers will appear here.")
            for who, said in chat[-14:]:
                with st.chat_message("assistant" if who == "Teacher" else "user",
                                     avatar="🧑‍🏫" if who == "Teacher" else "🙋"):
                    st.write(said)
        st.caption(f"❓ Doubts: {len(T.doubts)}   ·   📝 Questions answered: {len(T.quiz)}")

    if T.revision:
        st.divider()
        st.download_button("⬇️ Download revision sheet", T.revision,
                           file_name="revision_sheet.md", mime="text/markdown")
        st.markdown(T.revision)


live_view()

typed = st.chat_input("Or type your doubt here and press Enter")
if typed:
    T.command("ask", typed)
