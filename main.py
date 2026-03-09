import asyncio
import base64
import json
import math
from typing import Optional

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect, Form
from fastapi.responses import Response
from twilio.twiml.voice_response import VoiceResponse, Connect, Stream

import config
import usage
from pipeline import AudioPipeline

app = FastAPI(title="Buddhi", version="1.0.0")

# Active pipelines: call_sid -> AudioPipeline
_active_pipelines: dict = {}


@app.on_event("startup")
async def on_startup():
    """Pre-generate static TTS phrases at startup to reduce first-call latency."""
    try:
        from tts import preload_static_phrases
        preload_static_phrases()
        print("[Buddhi] Static TTS phrases preloaded.")
    except Exception as e:
        print(f"[Buddhi] TTS preload skipped (no credentials yet): {e}")


@app.get("/health")
async def health():
    return {"status": "ok", "service": "Buddhi"}


@app.post("/voice")
async def voice_webhook(request: Request):
    """
    Twilio calls this when someone dials the Buddhi number.
    Returns TwiML that either:
      (a) Plays a limit-reached message and hangs up, OR
      (b) Connects the call to our Media Stream WebSocket
    """
    form = await request.form()
    caller = form.get("From", "anonymous")

    response = VoiceResponse()

    # Pre-flight: check usage limit
    remaining = usage.get_remaining(caller)
    if remaining <= 0:
        lang = 'hi'  # Could be smarter, but Hindi is safer for India callers
        from prompts import LIMIT_REACHED_EN
        response.say(LIMIT_REACHED_EN, voice="Polly.Aditi", language="hi-IN")
        response.hangup()
        return Response(content=str(response), media_type="application/xml")

    # Connect to Media Stream WebSocket, passing caller number as a parameter
    ws_url = f"{config.SERVER_URL.replace('https://', 'wss://').replace('http://', 'ws://')}/media-stream"

    connect = Connect()
    stream = Stream(url=ws_url)
    stream.parameter(name="caller", value=caller)
    connect.append(stream)
    response.append(connect)

    return Response(content=str(response), media_type="application/xml")


@app.websocket("/media-stream")
async def media_stream(websocket: WebSocket):
    """
    Twilio Media Stream WebSocket.
    Receives audio from the caller, sends audio back.
    """
    await websocket.accept()
    pipeline: Optional[AudioPipeline] = None

    async def send_audio_to_twilio(mulaw_bytes: bytes) -> None:
        """Encode audio and send back to Twilio over the WebSocket."""
        if pipeline and pipeline._stream_sid:
            payload = base64.b64encode(mulaw_bytes).decode("utf-8")
            msg = json.dumps({
                "event": "media",
                "streamSid": pipeline._stream_sid,
                "media": {"payload": payload},
            })
            try:
                await websocket.send_text(msg)
            except Exception:
                pass

    # Extract caller number from the first 'start' message
    caller = "anonymous"

    try:
        async for message in websocket.iter_text():
            data = json.loads(message)
            event = data.get("event")

            # On 'start', we know the caller and can create the pipeline
            if event == "start":
                params = data.get("start", {}).get("customParameters", {})
                caller = params.get("caller", "anonymous")

                pipeline = AudioPipeline(
                    caller_number=caller,
                    send_audio_fn=send_audio_to_twilio,
                )
                _active_pipelines[data["start"].get("callSid", "unknown")] = pipeline
                await pipeline.start()

            # Forward all messages to the pipeline
            if pipeline:
                await pipeline.handle_twilio_message(message)

    except WebSocketDisconnect:
        pass
    except Exception as e:
        print(f"[WebSocket] Error: {e}")
    finally:
        if pipeline:
            await pipeline.stop()


@app.post("/call-status")
async def call_status(
    CallSid: Optional[str] = Form(None),
    CallStatus: Optional[str] = Form(None),
    CallDuration: Optional[str] = Form(None),
    From: Optional[str] = Form(None),
):
    """
    Twilio posts here when a call ends.
    We use CallDuration (seconds) as the ground-truth for usage recording.
    The pipeline also records usage on stop(), but this is the authoritative update.
    """
    if CallDuration and From:
        minutes = math.ceil(int(CallDuration) / 60 * 10) / 10  # round up to 0.1 min
        try:
            usage.increment_usage(From, minutes)
        except Exception as e:
            print(f"[Status] Usage update failed: {e}")

    # Clean up pipeline reference
    if CallSid and CallSid in _active_pipelines:
        del _active_pipelines[CallSid]

    return Response(status_code=200)
