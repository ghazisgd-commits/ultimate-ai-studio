import streamlit as st
import edge_tts
import asyncio
import os
import google.generativeai as genai
from youtube_transcript_api import YouTubeTranscriptApi
from bs4 import BeautifulSoup
import requests
from deep_translator import GoogleTranslator
import PyPDF2
from PIL import Image
import io
import tempfile
import time
from huggingface_hub import InferenceClient

# --- Page Config ---
st.set_page_config(page_title="Ultimate AI Media Lab", page_icon="🎙️", layout="wide")

# --- 🔐 API KEYS SETUP (SECURE) ---
# یہ کوڈ اب چابیاں کوڈ میں نہیں رکھے گا، بلکہ آپ کے سسٹم کے خفیہ خانے سے مانگے گا
try:
    DEFAULT_API_KEY = st.secrets["GEMINI_API_KEY"]
    HF_TOKEN = st.secrets["HF_TOKEN"]
except:
    # اگر سیکرٹس نہ ملیں تو یوزر کو بتائے گا
    st.error("❌ API Keys not found! Please check your .streamlit/secrets.toml file.")
    st.stop()

# --- SESSION STATE SETUP ---
if 'audio_bytes' not in st.session_state: st.session_state.audio_bytes = None
if 'final_script' not in st.session_state: st.session_state.final_script = ""
if 'audio_filename' not in st.session_state: st.session_state.audio_filename = "audio.mp3"
if 'music_bytes' not in st.session_state: st.session_state.music_bytes = None

# --- UI STYLING ---
st.markdown("""
<style>
    .stApp { background-color: #050505; color: #e0e0e0; }
    h1 { background: -webkit-linear-gradient(45deg, #00ff87, #60efff); -webkit-background-clip: text; -webkit-text-fill-color: transparent; text-align: center; font-weight: bold; }
    div.stButton > button {
        background: linear-gradient(90deg, #00c6ff, #0072ff);
        color: white; font-weight: bold; border-radius: 10px; border: none;
        padding: 12px; width: 100%;
    }
    .stTextInput>div>div>input, .stTextArea>div>div>textarea {
        background-color: #1a1a1a; color: white; border-radius: 10px; border: 1px solid #333;
    }
</style>
""", unsafe_allow_html=True)

# --- VOICE DATABASE ---
BASE_VOICES = {
    "Urdu (Pakistan) 🇵🇰": ["ur-PK-AsadNeural", "ur-PK-UzmaNeural"],
    "Hindi (India) 🇮🇳": ["hi-IN-MadhurNeural", "hi-IN-SwaraNeural"],
    "English (USA) 🇺🇸": ["en-US-GuyNeural", "en-US-JennyNeural"],
    "Arabic (Saudi Arabia) 🇸🇦": ["ar-SA-HamedNeural", "ar-SA-ZariyahNeural"],
    "Pashto (Afghanistan) 🇦🇫": ["ps-AF-GulNawazNeural", "ps-AF-LatifaNeural"],
    "Chinese (Mandarin) 🇨🇳": ["zh-CN-YunxiNeural", "zh-CN-XiaoxiaoNeural"],
    "Spanish (Spain) 🇪🇸": ["es-ES-AlvaroNeural", "es-ES-ElviraNeural"],
    "French (France) 🇫🇷": ["fr-FR-HenriNeural", "fr-FR-DeniseNeural"],
    "German (Germany) 🇩🇪": ["de-DE-ConradNeural", "de-DE-KatjaNeural"],
    "Russian (Russia) 🇷🇺": ["ru-RU-DmitryNeural", "ru-RU-SvetlanaNeural"],
    "Japanese (Japan) 🇯🇵": ["ja-JP-KeitaNeural", "ja-JP-NanamiNeural"],
    "Korean (Korea) 🇰🇷": ["ko-KR-InJoonNeural", "ko-KR-SunHiNeural"],
    "Turkish (Turkey) 🇹🇷": ["tr-TR-AhmetNeural", "tr-TR-EmelNeural"],
    "Italian (Italy) 🇮🇹": ["it-IT-DiegoNeural", "it-IT-ElsaNeural"],
    "Portuguese (Brazil) 🇧🇷": ["pt-BR-AntonioNeural", "pt-BR-FranciscaNeural"],
    "Indonesian (Indonesia) 🇮🇩": ["id-ID-ArdiNeural", "id-ID-GadisNeural"],
    "Bengali (India) 🇮🇳": ["bn-IN-BashkarNeural", "bn-IN-TanishaaNeural"],
    "Tamil (India) 🇮🇳": ["ta-IN-ValluvarNeural", "ta-IN-PallaviNeural"],
    "Persian (Iran) 🇮🇷": ["fa-IR-FaridNeural", "fa-IR-DilaraNeural"],
    "Dutch (Netherlands) 🇳🇱": ["nl-NL-MaartenNeural", "nl-NL-FennaNeural"],
    "Thai (Thailand) 🇹🇭": ["th-TH-NiwatNeural", "th-TH-PremwadeeNeural"],
    "Vietnamese (Vietnam) 🇻🇳": ["vi-VN-NamMinhNeural", "vi-VN-HoaiMyNeural"]
}

# --- HELPER FUNCTIONS ---
def get_characters_for_language(lang_name):
    base_ids = BASE_VOICES.get(lang_name, ["en-US-GuyNeural", "en-US-JennyNeural"])
    male_id = base_ids[0]
    female_id = base_ids[1] if len(base_ids) > 1 else base_ids[0]
    return {
        "1. Standard Male": {"id": male_id, "pitch": "+0Hz", "rate": "+0%"},
        "2. Standard Female": {"id": female_id, "pitch": "+0Hz", "rate": "+0%"},
        "3. Old Man": {"id": male_id, "pitch": "-15Hz", "rate": "-10%"},
        "4. Old Woman": {"id": female_id, "pitch": "-10Hz", "rate": "-15%"},
        "5. Young Boy": {"id": male_id, "pitch": "+35Hz", "rate": "+5%"},
        "6. Little Girl": {"id": female_id, "pitch": "+40Hz", "rate": "+5%"},
        "7. Reporter": {"id": male_id, "pitch": "+2Hz", "rate": "+15%"},
        "8. Horror/Deep": {"id": male_id, "pitch": "-25Hz", "rate": "-15%"},
        "9. Heroic": {"id": male_id, "pitch": "-5Hz", "rate": "+5%"},
        "10. Whisper": {"id": female_id, "pitch": "+5Hz", "rate": "-20%"}
    }

def get_active_key(user_key):
    return user_key if user_key and len(user_key) > 10 else DEFAULT_API_KEY

def translate_text(text, target_lang):
    try:
        lang_code = "en"
        if "Urdu" in target_lang: lang_code = "ur"
        elif "Hindi" in target_lang: lang_code = "hi"
        return GoogleTranslator(source='auto', target=lang_code).translate(text)
    except: return text

def process_file_with_gemini(uploaded_file, api_key, prompt):
    try:
        genai.configure(api_key=api_key)
        model_name = 'gemini-2.0-flash' 
        
        suffix = ".pdf" if uploaded_file.type == "application/pdf" else ".jpg"
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(uploaded_file.getvalue())
            tmp_path = tmp.name

        uploaded_content = genai.upload_file(tmp_path)
        
        while uploaded_content.state.name == "PROCESSING":
            time.sleep(1)
            uploaded_content = genai.get_file(uploaded_content.name)

        model = genai.GenerativeModel(model_name)
        response = model.generate_content([uploaded_content, prompt])
        
        os.remove(tmp_path)
        return response.text
    except Exception as e:
        return f"Error: {e}"

def get_yt_content_or_fallback(url):
    try:
        from urllib.parse import urlparse, parse_qs
        query = urlparse(url)
        if query.hostname == 'youtu.be': video_id = query.path[1:]
        else: video_id = parse_qs(query.query)['v'][0]
        transcript = YouTubeTranscriptApi.get_transcript(video_id)
        full_text = " ".join([i['text'] for i in transcript])[:20000]
        return full_text if len(full_text) > 50 else "NO_TRANSCRIPT_FOUND"
    except:
        try:
            response = requests.get(url, timeout=5)
            soup = BeautifulSoup(response.text, 'html.parser')
            title = soup.find('meta', property='og:title')['content']
            return f"Title: {title}. (Transcript unavailable)."
        except: return "NETWORK_ERROR"

def get_website_content(url):
    try:
        headers = {'User-Agent': 'Mozilla/5.0'}
        response = requests.get(url, headers=headers, timeout=10)
        soup = BeautifulSoup(response.text, 'html.parser')
        paragraphs = soup.find_all('p')
        content = " ".join([p.get_text() for p in paragraphs])[:20000]
        return content if len(content) > 50 else "WEBSITE_EMPTY"
    except Exception as e: return f"NETWORK_ERROR: {e}"

def generate_ai_music(prompt):
    API_URL = "https://router.huggingface.co/models/facebook/musicgen-small"
    headers = {"Authorization": f"Bearer {HF_TOKEN}"}
    try:
        response = requests.post(API_URL, headers=headers, json={"inputs": prompt})
        return response.content if response.status_code == 200 else None
    except: return None

async def generate_audio(text, voice_id, pitch, rate):
    communicate = edge_tts.Communicate(text, voice_id, pitch=pitch, rate=rate)
    audio_data = b""
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            audio_data += chunk["data"]
    return audio_data

# --- SIDEBAR ---
with st.sidebar:
    st.header("⚙️ Settings")
    user_key = st.text_input("API Key (Optional)", type="password", placeholder="Default Key Active ✅")
    active_key = get_active_key(user_key)
    st.divider()
    st.header("🌍 Voice")
    lang = st.selectbox("Language", list(BASE_VOICES.keys()))
    chars = get_characters_for_language(lang)
    char_name = st.selectbox("Narrator", list(chars.keys()))
    char_data = chars[char_name]

# --- TABS ---
tabs = st.tabs(["🗣️ Dubbing", "📄 Doc/Image", "💡 Story Writer", "📺 YouTube", "🌐 Web", "🎵 AI Music"])

# 1. DUBBING
with tabs[0]:
    st.subheader("🗣️ Auto Dubbing")
    raw = st.text_area("Enter Text:", height=150)
    if st.button("🚀 Translate"):
        if raw:
            st.session_state.final_script = translate_text(raw, lang)
            st.success("Translated!")

# 2. DOC/IMAGE
with tabs[1]:
    st.subheader("📄 Book/Image to Story")
    up_file = st.file_uploader("Upload PDF/Image", type=["pdf", "jpg", "png"])
    wc = st.number_input("Words:", 100, 10000, 500, key="doc_wc")
    
    if st.button("🧠 Extract & Write"):
        if up_file and active_key:
            with st.spinner("AI Reading..."):
                target_lang = lang.split(" ")[0]
                prompt = f"""
                Act as a Storyteller.
                1. Read the document/image.
                2. Write a CREATIVE STORY based on it.
                3. IMPORTANT: Write ONLY in {target_lang} language. Do NOT use English if target is Urdu.
                4. LENGTH: Approx {wc} words.
                """
                result = process_file_with_gemini(up_file, active_key, prompt)
                if "Error" not in result:
                    st.session_state.final_script = result
                    st.success("Done!")
                else: st.error(result)
        else: st.error("Upload file first.")

# 3. STORY WRITER
with tabs[2]:
    st.subheader("💡 Story Generator")
    topic = st.text_input("Topic:")
    style = st.selectbox("Style", ["Horror", "Funny", "Action"])
    w_count = st.number_input("Words:", 100, 5000, 1000, key="st_wc")
    if st.button("📝 Write Story"):
        if topic and active_key:
            with st.spinner("Writing..."):
                try:
                    genai.configure(api_key=active_key)
                    model = genai.GenerativeModel('gemini-2.0-flash')
                    prompt = f"Write a {style} story about '{topic}' in {lang.split()[0]}. Length: {w_count} words."
                    st.session_state.final_script = model.generate_content(prompt).text
                    st.success("Generated!")
                except Exception as e: st.error(f"Error: {e}")

# 4. YOUTUBE
with tabs[3]:
    st.subheader("📺 YouTube Summarizer")
    yt = st.text_input("YouTube Link:")
    if st.button("🎥 Analyze"):
        if yt and active_key:
            with st.spinner("Processing..."):
                txt = get_yt_content_or_fallback(yt)
                if "ERROR" in txt: st.error(txt)
                else:
                    try:
                        genai.configure(api_key=active_key)
                        model = genai.GenerativeModel('gemini-2.0-flash')
                        res = model.generate_content(f"Summarize in {lang.split()[0]}: {txt}")
                        st.session_state.final_script = res.text
                        st.success("Done!")
                    except Exception as e: st.error(f"AI Error: {e}")

# 5. WEB READER
with tabs[4]:
    st.subheader("🌐 Website Reader")
    url = st.text_input("URL:")
    if st.button("📖 Read"):
        if url and active_key:
            with st.spinner("Reading..."):
                content = get_website_content(url)
                if "ERROR" in content or "EMPTY" in content: st.error(content)
                else:
                    try:
                        genai.configure(api_key=active_key)
                        model = genai.GenerativeModel('gemini-2.0-flash')
                        res = model.generate_content(f"Summarize in {lang.split()[0]}: {content}")
                        st.session_state.final_script = res.text
                        st.success("Done!")
                    except Exception as e: st.error(f"AI Error: {e}")

# 6. MUSIC
with tabs[5]:
    st.subheader("🎵 AI Music Lab")
    m_prompt = st.text_input("Music Desc:")
    if st.button("🎹 Generate"):
        with st.spinner("Composing..."):
            st.session_state.music_bytes = generate_ai_music(m_prompt)
            if st.session_state.music_bytes: st.success("Created!")
            else: st.error("Failed. Try again later.")
    
    if st.session_state.music_bytes:
        st.audio(st.session_state.music_bytes, format='audio/mpeg')
        st.download_button("📥 Download", st.session_state.music_bytes, "music.mp3", "audio/mpeg")

# --- FINAL AUDIO ---
st.divider()
st.markdown("### 🎧 Final Production")
final_text = st.text_area("Script:", value=st.session_state.final_script, height=200)

c1, c2 = st.columns([3, 1])
with c1:
    if st.button("🔊 GENERATE VOICE AUDIO"):
        if final_text:
            try:
                with st.spinner("Generating..."):
                    loop = asyncio.new_event_loop()
                    asyncio.set_event_loop(loop)
                    audio_bytes = loop.run_until_complete(generate_audio(final_text, char_data['id'], char_data['pitch'], char_data['rate']))
                    st.session_state.audio_bytes = audio_bytes
                    st.rerun()
            except Exception as e: st.error(f"Audio Error: {e}")
with c2:
    if st.button("🗑️ Clear"):
        st.session_state.audio_bytes = None
        st.rerun()

if st.session_state.audio_bytes:
    st.success("✅ Audio Ready!")
    st.audio(st.session_state.audio_bytes, format='audio/mpeg')
    st.download_button("📥 Download MP3", st.session_state.audio_bytes, st.session_state.audio_filename, "audio/mpeg")