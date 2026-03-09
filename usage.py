from datetime import datetime
from typing import Optional
from supabase import create_client, Client
import config

_client: Optional[Client] = None

def _get_client() -> Client:
    global _client
    if _client is None:
        _client = create_client(config.SUPABASE_URL, config.SUPABASE_KEY)
    return _client

def _month_key() -> str:
    return datetime.utcnow().strftime("%Y-%m")

def get_usage(phone_number: str) -> float:
    """Return minutes used by this number in the current month. 0.0 if never called or DB unreachable."""
    try:
        result = (
            _get_client()
            .table("usage_tracking")
            .select("minutes_used")
            .eq("phone_number", phone_number)
            .eq("month_key", _month_key())
            .execute()
        )
        if result.data:
            return float(result.data[0]["minutes_used"])
        return 0.0
    except Exception as e:
        print(f"[Usage] get_usage failed (allowing call): {e}")
        return 0.0  # Fail open — allow the call

def get_remaining(phone_number: str) -> float:
    """Return remaining free minutes for this number this month."""
    used = get_usage(phone_number)
    return max(0.0, config.FREE_TIER_MINUTES - used)

def increment_usage(phone_number: str, minutes: float) -> None:
    """Add minutes to this number's usage for the current month. Upserts safely."""
    import math
    minutes = math.ceil(minutes * 10) / 10  # round up to nearest 0.1 min

    _get_client().rpc(
        "upsert_usage",
        {
            "p_phone": phone_number,
            "p_month": _month_key(),
            "p_minutes": minutes,
        },
    ).execute()

def is_over_limit(phone_number: str) -> bool:
    return get_remaining(phone_number) <= 0.0
