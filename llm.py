from typing import List, Dict
from anthropic import Anthropic
import config
from prompts import SYSTEM_PROMPT

MODEL = "claude-haiku-4-5-20251001"
MAX_TOKENS = 200       # Keep responses short for voice
MAX_HISTORY = 10       # Number of turns (user+assistant pairs) to retain

_client: Anthropic = None

def _get_client() -> Anthropic:
    global _client
    if _client is None:
        _client = Anthropic(api_key=config.ANTHROPIC_API_KEY)
    return _client


class ConversationManager:
    """Holds conversation history for a single call. One instance per active call."""

    def __init__(self):
        self.messages: List[Dict[str, str]] = []

    def add_user(self, text: str) -> None:
        self.messages.append({"role": "user", "content": text})
        self._trim()

    def add_assistant(self, text: str) -> None:
        self.messages.append({"role": "assistant", "content": text})
        self._trim()

    def _trim(self) -> None:
        """Keep only the last MAX_HISTORY*2 messages (pairs of user+assistant)."""
        max_messages = MAX_HISTORY * 2
        if len(self.messages) > max_messages:
            self.messages = self.messages[-max_messages:]

    def get_response(self, user_text: str, language: str = 'en') -> str:
        """
        Add user message, call Claude Haiku 4.5, add response, return response text.
        language hint is injected into the system prompt context.
        """
        lang_hint = " Respond in Hindi." if language == 'hi' else " Respond in English."
        self.add_user(user_text)

        response = _get_client().messages.create(
            model=MODEL,
            max_tokens=MAX_TOKENS,
            system=SYSTEM_PROMPT + lang_hint,
            messages=self.messages,
        )
        reply = response.content[0].text.strip()
        self.add_assistant(reply)
        return reply
