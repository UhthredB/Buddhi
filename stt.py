"""
Deepgram streaming STT via direct WebSocket connection.
No SDK needed — uses the websockets library directly.
Compatible with Python 3.9+.
"""
import asyncio
import json
from typing import Callable, Optional

import websockets

import config

DEEPGRAM_WS_URL = (
    "wss://api.deepgram.com/v1/listen"
    "?model=nova-3"
    "&language=multi"           # Hindi + English code-switching
    "&encoding=mulaw"
    "&sample_rate=8000"
    "&channels=1"
    "&punctuate=true"
    "&interim_results=false"    # Only final transcripts
    "&endpointing=200"          # 200ms silence → end of utterance
    "&utterance_end_ms=1000"
)


class DeepgramStream:
    """
    Opens a WebSocket to Deepgram and streams mulaw audio.
    Calls on_transcript(text) whenever a final transcript is ready.
    """

    def __init__(self, on_transcript: Callable[[str], None]):
        self._on_transcript = on_transcript
        self._ws: Optional[websockets.WebSocketClientProtocol] = None
        self._receiver_task: Optional[asyncio.Task] = None
        self._running = False

    async def start(self) -> None:
        """Connect to Deepgram and start the receive loop."""
        headers = {"Authorization": f"Token {config.DEEPGRAM_API_KEY}"}
        self._ws = await websockets.connect(DEEPGRAM_WS_URL, extra_headers=headers)
        self._running = True
        self._receiver_task = asyncio.create_task(self._receive_loop())

    async def send_audio(self, audio_bytes: bytes) -> None:
        """Send raw mulaw audio bytes to Deepgram."""
        if self._ws and self._running:
            try:
                await self._ws.send(audio_bytes)
            except Exception as e:
                print(f"[STT] send error: {e}")

    async def stop(self) -> None:
        """Close the Deepgram connection."""
        self._running = False
        if self._ws:
            try:
                # Send close stream signal
                await self._ws.send(json.dumps({"type": "CloseStream"}))
                await self._ws.close()
            except Exception:
                pass
            self._ws = None
        if self._receiver_task:
            self._receiver_task.cancel()
            try:
                await self._receiver_task
            except asyncio.CancelledError:
                pass

    async def _receive_loop(self) -> None:
        """Listen for transcription results from Deepgram."""
        try:
            async for message in self._ws:
                if not self._running:
                    break
                try:
                    data = json.loads(message)
                    msg_type = data.get("type", "")

                    if msg_type == "Results":
                        channel = data.get("channel", {})
                        alternatives = channel.get("alternatives", [])
                        if alternatives:
                            transcript = alternatives[0].get("transcript", "").strip()
                            is_final = data.get("is_final", False)
                            if transcript and is_final:
                                self._on_transcript(transcript)

                except (json.JSONDecodeError, KeyError):
                    pass
        except websockets.ConnectionClosed:
            pass
        except Exception as e:
            print(f"[STT] receive error: {e}")
