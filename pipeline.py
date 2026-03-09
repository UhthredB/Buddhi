import asyncio
import audioop
import base64
import json
import time
from typing import Optional, Callable, Awaitable

import config
from stt import DeepgramStream
from llm import ConversationManager
from tts import synthesize, detect_language
from prompts import (
    GREETING_BILINGUAL,
    LIMIT_REACHED_EN, LIMIT_REACHED_HI,
    LIMIT_WARNING_EN, LIMIT_WARNING_HI,
)
import usage


class AudioPipeline:
    """
    Manages one complete call: audio in → STT → LLM → TTS → audio out.

    Usage:
        pipeline = AudioPipeline(caller_number, send_fn)
        await pipeline.start()
        await pipeline.handle_twilio_message(raw_ws_message)  # called per WS message
        await pipeline.stop()
    """

    def __init__(
        self,
        caller_number: str,
        send_audio_fn: Callable[[bytes], Awaitable[None]],
    ):
        self.caller_number = caller_number
        self._send_audio = send_audio_fn
        self._stream_sid: Optional[str] = None
        self._call_sid: Optional[str] = None
        self._start_time: float = 0.0

        # Async queues connecting pipeline stages
        self._tts_queue: asyncio.Queue = asyncio.Queue()

        # State
        self._running = False
        self._warned = False        # Have we warned about limit?
        self._language = 'en'       # Current detected language

        # Per-call objects
        self._stt = DeepgramStream(on_transcript=self._on_transcript)
        self._conv = ConversationManager()

        # Background tasks
        self._tasks = []

    # ── Lifecycle ────────────────────────────────────────────────────────────

    async def start(self) -> None:
        """Start the pipeline. Opens Deepgram, plays greeting, starts background tasks."""
        self._running = True
        self._start_time = time.time()

        # Check if caller is already over limit before doing anything
        if usage.is_over_limit(self.caller_number):
            lang = 'hi'  # default to bilingual for unknown
            msg = LIMIT_REACHED_EN
            await self._speak(msg, lang='en')
            self._running = False
            return

        # Start Deepgram connection
        await self._stt.start()

        # Play greeting
        await self._speak(GREETING_BILINGUAL, lang='en')

        # Start background TTS sender and cutoff monitor
        self._tasks = [
            asyncio.create_task(self._tts_sender_loop()),
            asyncio.create_task(self._cutoff_monitor()),
        ]

    async def stop(self) -> None:
        """Tear down all resources and record usage."""
        self._running = False
        for task in self._tasks:
            task.cancel()
        await self._stt.stop()
        self._record_usage()

    # ── Twilio message handling ───────────────────────────────────────────────

    async def handle_twilio_message(self, message: str) -> None:
        """Called for every raw WebSocket message from Twilio."""
        try:
            data = json.loads(message)
        except json.JSONDecodeError:
            return

        event = data.get("event")

        if event == "start":
            self._stream_sid = data["start"]["streamSid"]
            self._call_sid = data["start"]["callSid"]

        elif event == "media":
            if not self._running:
                return
            # Decode base64 mulaw audio from Twilio and forward to Deepgram
            payload = data["media"]["payload"]
            audio_bytes = base64.b64decode(payload)
            await self._stt.send_audio(audio_bytes)

        elif event == "stop":
            await self.stop()

    # ── Transcript handler (called by Deepgram) ───────────────────────────────

    def _on_transcript(self, transcript: str) -> None:
        """Receive a final transcript and schedule LLM processing."""
        if not self._running or not transcript.strip():
            return
        # Schedule async processing from sync callback
        asyncio.create_task(self._process_transcript(transcript))

    async def _process_transcript(self, transcript: str) -> None:
        """STT → detect language → LLM → put TTS response in queue."""
        if not self._running:
            return

        # Detect language for this turn
        self._language = detect_language(transcript)

        # Get LLM response
        try:
            response_text = self._conv.get_response(transcript, language=self._language)
        except Exception as e:
            print(f"[LLM] Error: {e}")
            return

        # Queue the TTS synthesis
        await self._tts_queue.put((response_text, self._language))

    # ── TTS sender ────────────────────────────────────────────────────────────

    async def _tts_sender_loop(self) -> None:
        """Consume TTS queue, synthesize, and send audio to Twilio."""
        while self._running:
            try:
                text, lang = await asyncio.wait_for(self._tts_queue.get(), timeout=1.0)
                await self._speak(text, lang)
            except asyncio.TimeoutError:
                continue
            except asyncio.CancelledError:
                break

    async def _speak(self, text: str, lang: str = 'en') -> None:
        """Synthesize text to mulaw audio and send it to the caller."""
        try:
            mulaw_bytes = synthesize(text, lang)
            await self._send_audio(mulaw_bytes)
        except Exception as e:
            print(f"[TTS] Error: {e}")

    # ── Mid-call cutoff monitor ───────────────────────────────────────────────

    async def _cutoff_monitor(self) -> None:
        """Check every 30 seconds if the caller has hit their free tier limit."""
        while self._running:
            await asyncio.sleep(30)
            if not self._running:
                break

            elapsed_minutes = (time.time() - self._start_time) / 60.0
            stored_usage = usage.get_usage(self.caller_number)
            total_projected = stored_usage + elapsed_minutes

            remaining = config.FREE_TIER_MINUTES - total_projected

            if remaining <= 0:
                msg = LIMIT_REACHED_HI if self._language == 'hi' else LIMIT_REACHED_EN
                await self._speak(msg, self._language)
                self._running = False
                break
            elif remaining <= 2.0 and not self._warned:
                msg = LIMIT_WARNING_HI if self._language == 'hi' else LIMIT_WARNING_EN
                await self._speak(msg, self._language)
                self._warned = True

    # ── Usage recording ───────────────────────────────────────────────────────

    def _record_usage(self) -> None:
        """Record call duration to Supabase. Called once on stop()."""
        if self._start_time > 0:
            elapsed_minutes = (time.time() - self._start_time) / 60.0
            try:
                usage.increment_usage(self.caller_number, elapsed_minutes)
            except Exception as e:
                print(f"[Usage] Failed to record: {e}")
