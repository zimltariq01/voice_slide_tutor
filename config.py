# All settings in one place. Change values here, not in the code.
import os

# --- AI teacher (Ollama) ---
LLM_MODEL = "qwen2.5:3b"          # careful model: used for your doubts (fewer made-up answers)
FAST_LLM_MODEL = "qwen2.5:1.5b"   # about 2x faster on CPU: explains English slides in Fast mode
NON_ENGLISH_MODEL = "qwen2.5:3b"  # Urdu, Hindi, Arabic... (small models are weak there; "qwen2.5:7b"
                                  # writes better Urdu/Hindi/Arabic but is 2-3x slower and needs 16 GB RAM)
NUM_CTX = 2048                    # smaller = faster on CPU
MAX_TOKENS = 140                  # keeps explanations short
MAX_TOKENS_NON_LATIN = 320        # Urdu, Hindi, Arabic need more tokens for the same sentence
ONLINE_TIMEOUT = 20               # seconds to wait for the online AI before using Ollama
MAX_SLIDE_CHARS = 1500            # long slides are cut, so the AI starts faster
KEEP_ALIVE = "30m"                # keep the model in memory (no reload between slides)
EXPLAIN_TEMPERATURE = 0.2         # low = sticks to the slide, less made-up content
ANSWER_TEMPERATURE = 0.1
PREPARE_AHEAD = 3                 # slides explained in the background before the teacher reaches them

# --- Speech to text (faster-whisper) ---
WHISPER_SIZE = "small"            # "base" = faster but bad for Urdu; "medium" = best, needs a strong laptop
WHISPER_DEVICE = "cpu"            # "cuda" if you have an NVIDIA GPU
WHISPER_COMPUTE = "int8"          # int8 = low memory on CPU

# --- Teacher's voice ---
VOICE_ENGINE = "edge"             # edge = clear online voice (default). auto = Edge -> Piper -> espeak-ng
EDGE_VOICE = "en-US-AriaNeural"   # used when no language is chosen
PLAY_RATE = 24000                 # the teacher's voice is played on the laptop speakers at this rate
SENTENCE_GAP = 0.18               # short natural pause between sentences (seconds)

# --- Teaching languages: voice, how the AI should write, and the fixed sentences ---
LANGUAGES = {
    "English": {"stt": "en", "not_covered": "Sorry, that is not covered in these slides, so I will not guess.", "voice": "en-US-AriaNeural", "switch": "Okay, let's continue in English.",
        "write": "natural, simple spoken English",
        "ask": "Yes, please ask your doubt. I am listening.",
        "clear": "Is it clear? Say okay to continue, or ask again.",
        "resume": "Great. Let's continue from where we stopped.",
        "again": "Sorry, I could not hear you. Please say it again.",
        "quiz": "Quick question.", "end": "The lecture is finished. Your revision sheet is ready. Well done!"},
    "Urdu": {"stt": "ur", "not_covered": "معاف کیجیے، یہ بات ان سلائیڈز میں نہیں ہے، اس لیے میں اندازہ نہیں لگاؤں گی۔", "voice": "ur-PK-UzmaNeural", "switch": "ٹھیک ہے، اب ہم اردو میں بات کرتے ہیں۔",
        "write": "natural spoken Urdu in Urdu script, the way a friendly Pakistani university teacher talks in class. Use simple everyday Urdu words, not heavy formal or bookish Urdu. Keep data science technical terms in English letters (for example data, model, regression, dataset)",
        "ask": "جی، اپنا سوال پوچھیں۔ میں سن رہی ہوں۔",
        "clear": "کیا بات سمجھ آ گئی؟ آگے چلنے کے لیے اوکے کہیں، یا دوبارہ پوچھیں۔",
        "resume": "بہت اچھا۔ وہیں سے آگے چلتے ہیں جہاں ہم رکے تھے۔",
        "again": "معاف کیجیے، آواز نہیں آئی۔ دوبارہ بولیں۔",
        "quiz": "ایک چھوٹا سا سوال۔", "end": "لیکچر ختم ہو گیا۔ آپ کی ریویژن شیٹ تیار ہے۔ شاباش!"},
    "Roman Urdu": {"stt": "ur", "not_covered": "Maaf kijiye, yeh baat in slides mein nahi hai, is liye main andaza nahi lagaungi.", "voice": "en-IN-NeerjaNeural", "switch": "Theek hai, ab hum Urdu mein baat karte hain.",
        "write": "Roman Urdu: natural spoken Urdu written in English letters, the way a Pakistani teacher talks (for example: 'Dekhiye, regression ka matlab hai ke hum ek line fit karte hain.'). Keep technical terms in English",
        "ask": "Ji, apna sawal poochiye. Main sun rahi hoon.",
        "clear": "Kya baat samajh aa gayi? Aage chalne ke liye okay kahiye, ya dobara poochiye.",
        "resume": "Bohat acha. Wahin se aage chalte hain jahan hum ruke thay.",
        "again": "Maaf kijiye, awaaz nahi aayi. Dobara boliye.",
        "quiz": "Ek chhota sa sawal.", "end": "Lecture khatam ho gaya. Aap ki revision sheet tayyar hai. Shabash!"},
    "Hindi": {"stt": "hi", "not_covered": "माफ़ कीजिए, यह बात इन स्लाइड्स में नहीं है, इसलिए मैं अंदाज़ा नहीं लगाऊँगी।", "voice": "hi-IN-SwaraNeural", "switch": "ठीक है, अब हम हिंदी में बात करते हैं।",
        "write": "natural spoken Hindi in Devanagari script, the way a friendly Indian teacher talks in class. Use simple everyday Hindustani words, not heavy Sanskrit words. Keep data science technical terms in English letters",
        "ask": "जी, अपना सवाल पूछिए। मैं सुन रही हूँ।",
        "clear": "क्या बात समझ आ गई? आगे चलने के लिए ओके कहिए, या दोबारा पूछिए।",
        "resume": "बहुत अच्छा। वहीं से आगे चलते हैं जहाँ हम रुके थे।",
        "again": "माफ़ कीजिए, आवाज़ नहीं आई। दोबारा बोलिए।",
        "quiz": "एक छोटा सा सवाल।", "end": "लेक्चर खत्म हो गया। आपकी रिवीज़न शीट तैयार है। शाबाश!"},
    "Arabic": {"stt": "ar", "not_covered": "عذراً، هذا غير موجود في هذه الشرائح، لذلك لن أخمّن.", "voice": "ar-SA-ZariyahNeural", "switch": "حسناً، لنكمل الآن بالعربية.",
        "write": "clear, simple Modern Standard Arabic, the way a friendly teacher explains in class. Keep technical terms in English letters when there is no common Arabic word",
        "ask": "نعم، تفضل اسأل سؤالك. أنا أستمع.",
        "clear": "هل الفكرة واضحة؟ قل حسناً للمتابعة، أو اسأل مرة أخرى.",
        "resume": "ممتاز. لنكمل من حيث توقفنا.",
        "again": "عذراً، لم أسمعك. من فضلك أعد مرة أخرى.",
        "quiz": "سؤال سريع.", "end": "انتهت المحاضرة. ورقة المراجعة جاهزة. أحسنت!"},
    "Spanish": {"stt": "es", "not_covered": "Lo siento, eso no aparece en estas diapositivas, así que no voy a adivinar.", "voice": "es-ES-ElviraNeural", "switch": "Muy bien, sigamos en español.",
        "write": "natural, simple spoken Spanish, like a friendly teacher in class",
        "ask": "Sí, haz tu pregunta. Te escucho.",
        "clear": "¿Está claro? Di okay para continuar, o pregunta otra vez.",
        "resume": "Muy bien. Sigamos donde lo dejamos.",
        "again": "Perdona, no te escuché. Repítelo, por favor.",
        "quiz": "Una pregunta rápida.", "end": "La clase ha terminado. Tu hoja de repaso está lista. ¡Muy bien!"},
    "French": {"stt": "fr", "not_covered": "Désolée, ce n'est pas dans ces diapositives, donc je ne vais pas deviner.", "voice": "fr-FR-DeniseNeural", "switch": "D'accord, continuons en français.",
        "write": "natural, simple spoken French, like a friendly teacher in class",
        "ask": "Oui, pose ta question. Je t'écoute.",
        "clear": "C'est clair ? Dis okay pour continuer, ou pose une autre question.",
        "resume": "Très bien. Reprenons là où nous nous sommes arrêtés.",
        "again": "Pardon, je ne t'ai pas entendu. Répète, s'il te plaît.",
        "quiz": "Petite question.", "end": "Le cours est terminé. Ta fiche de révision est prête. Bravo !"},
}
EDGE_TIMEOUT = 15                 # seconds before we give up on Edge and use offline voice
PIPER_VOICE = "en_US-lessac-medium"   # clear offline voice (about 60 MB, downloaded once)
TTS_RATE = 165                    # espeak-ng speed (words per minute)

# --- Microphone ---
SAMPLE_RATE = 16000               # whisper needs 16 kHz audio
SILENCE_THRESHOLD = 0.01          # raise to 0.02 if your room is noisy
SILENCE_SECONDS = 1.2             # stop listening after this much silence
WAIT_FOR_SPEECH_SECONDS = 7       # give up if you say nothing for this long
MAX_RECORD_SECONDS = 25           # longest doubt you can speak

# --- Hands-free: interrupt the teacher just by talking ---
HANDS_FREE = True                 # also switchable in the sidebar
BARGE_IN_SECONDS = 0.4            # you must talk this long to stop the teacher (coughs are ignored)
BARGE_IN_LEVEL = {"Low": 0.05, "Medium": 0.03, "High": 0.018}   # how loud you must be
ECHO_MARGIN = {"Low": 3.2, "Medium": 2.2, "High": 1.6}          # how much louder than the teacher's echo

# --- Slides ---
SLIDE_DPI = 110                   # picture quality of slides
MIN_WORDS_FOR_QUIZ = 15           # skip quiz on title slides with few words

# --- OCR: read text from picture-only slides (needs: sudo apt install tesseract-ocr) ---
OCR_LANG = "eng"                  # Urdu text on slides too: "eng+urd" (sudo apt install tesseract-ocr-urd)
OCR_DPI = 200                     # sharper picture for OCR (higher = slower but more accurate)
OCR_MIN_WORDS = 8                 # run OCR when a slide has fewer words than this
OCR_MIN_PICTURE_SHARE = 0.15      # in PPTX, OCR pictures bigger than 15% of the slide

# --- Folders (full paths, so the app works from any folder) ---
HERE = os.path.dirname(os.path.abspath(__file__))
AUDIO_DIR = os.path.join(HERE, "audio")     # generated speech files
DATA_DIR = os.path.join(HERE, "data")       # saved doubts, quiz answers, revision sheets
LESSON_DIR = os.path.join(DATA_DIR, "lessons")   # explanations already written (reused next time)
VOICES_DIR = os.path.join(HERE, "voices")   # offline Piper voice
