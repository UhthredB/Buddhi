import os
import json
from dotenv import load_dotenv

load_dotenv()

def _require(key: str) -> str:
    val = os.getenv(key)
    if not val:
        raise RuntimeError(f"Missing required env var: {key}")
    return val

# Twilio
TWILIO_ACCOUNT_SID = _require("TWILIO_ACCOUNT_SID")
TWILIO_AUTH_TOKEN  = _require("TWILIO_AUTH_TOKEN")

# Deepgram
DEEPGRAM_API_KEY = _require("DEEPGRAM_API_KEY")

# Anthropic
ANTHROPIC_API_KEY = _require("ANTHROPIC_API_KEY")

# Google Cloud TTS — stored as a JSON string in the env var
GOOGLE_CREDENTIALS_JSON = _require("GOOGLE_CREDENTIALS_JSON")
GOOGLE_CREDENTIALS_DICT: dict = json.loads(GOOGLE_CREDENTIALS_JSON)

# Supabase
SUPABASE_URL = _require("SUPABASE_URL")
SUPABASE_KEY = _require("SUPABASE_KEY")

# App
FREE_TIER_MINUTES = float(os.getenv("FREE_TIER_MINUTES", "10"))
SERVER_URL = _require("SERVER_URL")

if __name__ == "__main__":
    print("Config OK")
    print(f"  Free tier: {FREE_TIER_MINUTES} min/number/month")
    print(f"  Server:    {SERVER_URL}")
