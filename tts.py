import audioop
from google.cloud import texttospeech
from google.oauth2 import service_account
import config

# Language detection — Devanagari Unicode range: U+0900 to U+097F
def detect_language(text: str) -> str:
    """Return 'hi' if text contains Devanagari characters, else 'en'."""
    for ch in text:
        if '\u0900' <= ch <= '\u097F':
            return 'hi'
    return 'en'

# Google TTS client — lazy init
_tts_client = None

def _get_tts_client() -> texttospeech.TextToSpeechClient:
    global _tts_client
    if _tts_client is None:
        creds = service_account.Credentials.from_service_account_info(
            config.GOOGLE_CREDENTIALS_DICT
        )
        _tts_client = texttospeech.TextToSpeechClient(credentials=creds)
    return _tts_client

# Voice configs per language
_VOICES = {
    'hi': texttospeech.VoiceSelectionParams(
        language_code='hi-IN',
        name='hi-IN-Neural2-A',
    ),
    'en': texttospeech.VoiceSelectionParams(
        language_code='en-US',
        name='en-US-Neural2-J',
    ),
}

# Cache for pre-generated static phrases {text+lang -> mulaw bytes}
_audio_cache: dict = {}

def synthesize(text: str, language: str = 'en') -> bytes:
    """
    Convert text to mulaw 8kHz audio bytes ready to send to Twilio.
    Uses an in-memory cache for repeated phrases.
    """
    cache_key = f"{language}:{text}"
    if cache_key in _audio_cache:
        return _audio_cache[cache_key]

    client = _get_tts_client()
    voice = _VOICES.get(language, _VOICES['en'])

    # Request LINEAR16 at 8kHz — we then convert to mulaw ourselves
    audio_config = texttospeech.AudioConfig(
        audio_encoding=texttospeech.AudioEncoding.LINEAR16,
        sample_rate_hertz=8000,
    )
    synthesis_input = texttospeech.SynthesisInput(text=text)
    response = client.synthesize_speech(
        input=synthesis_input,
        voice=voice,
        audio_config=audio_config,
    )

    # Strip the WAV header (44 bytes) to get raw PCM, then convert to mulaw
    raw_pcm = response.audio_content[44:]
    mulaw_audio = audioop.lin2ulaw(raw_pcm, 2)  # 2 bytes per sample (16-bit)

    _audio_cache[cache_key] = mulaw_audio
    return mulaw_audio

def preload_static_phrases() -> None:
    """Pre-generate and cache all static audio phrases at startup."""
    from prompts import (
        GREETING_BILINGUAL,
        LIMIT_REACHED_EN, LIMIT_REACHED_HI,
        LIMIT_WARNING_EN, LIMIT_WARNING_HI,
        THINKING_FILLER_EN, THINKING_FILLER_HI,
    )
    phrases = [
        (GREETING_BILINGUAL, 'en'),
        (LIMIT_REACHED_EN, 'en'),
        (LIMIT_REACHED_HI, 'hi'),
        (LIMIT_WARNING_EN, 'en'),
        (LIMIT_WARNING_HI, 'hi'),
        (THINKING_FILLER_EN, 'en'),
        (THINKING_FILLER_HI, 'hi'),
    ]
    for text, lang in phrases:
        synthesize(text, lang)
