"""HTTP API for ManjuTalk.

Run with::

    uvicorn manjutalk.api:app --host 0.0.0.0 --port 8000

Endpoints
---------
``GET  /api/health``      liveness + version
``GET  /api/catalogue``   voices and emotion styles
``POST /api/analyze``     text → reading / mora / phoneme plan (no audio)
``POST /api/synthesize``  text + voice/style → ``audio/wav`` or JSON
``GET  /``                the web UI (static)
"""

from __future__ import annotations

import base64
import hashlib
from pathlib import Path
from typing import Optional

import numpy as np
from fastapi import FastAPI, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__
from .engine import SR, synthesize, to_wav_bytes
from .text import analyze
from .voice import catalogue

BASE = Path(__file__).resolve().parent
STATIC = BASE.parent / "web"

app = FastAPI(title="ManjuTalk", version=__version__,
              description="From-scratch Japanese TTS with expression & symbol control.")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class TextIn(BaseModel):
    text: str = Field(..., examples=["こんにちは、まんじゅうトークです。"])
    use_dictionary: bool = True


class SynthIn(TextIn):
    voice: str = "anzu"
    style: str = "neutral"
    speed: float = Field(1.0, ge=0.3, le=2.5)
    pitch: float = Field(1.0, ge=0.5, le=2.0)
    intonation: float = Field(1.0, ge=0.0, le=2.0)
    breathiness: Optional[float] = Field(None, ge=0.0, le=1.5)
    volume: float = Field(1.0, ge=0.0, le=2.0)
    seed: int = 0
    format: str = "wav"


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "version": __version__, "sample_rate": SR}


@app.get("/api/catalogue")
def cat() -> dict:
    return catalogue()


@app.post("/api/analyze")
def api_analyze(body: TextIn) -> dict:
    a = analyze(body.text, use_dictionary=body.use_dictionary)
    return {
        "reading": a.reading,
        "moras": [
            {
                "kana": m.kana,
                "phones": m.phones,
                "accent": m.accent,
                "devoice": m.devoice,
                "emphasis": m.emphasis,
                "pause_after": m.pause_after,
            }
            for m in a.moras
        ],
        "phones": [p for m in a.moras for p in m.phones],
        "segments": [{"text": s.text, "pause_after": s.pause_after} for s in a.segments],
    }


@app.post("/api/synthesize")
def api_synthesize(body: SynthIn, download: bool = Query(False)) -> Response:
    if not body.text.strip():
        return JSONResponse({"error": "text is empty"}, status_code=400)

    result = synthesize(
        body.text,
        voice_id=body.voice,
        style_id=body.style,
        speed=body.speed,
        pitch=body.pitch,
        intonation=body.intonation,
        breathiness=body.breathiness,
        volume=body.volume,
        seed=body.seed,
        use_dictionary=body.use_dictionary,
    )
    wav = to_wav_bytes(result.audio, result.sample_rate)
    headers = {}
    if download:
        digest = hashlib.sha1(wav).hexdigest()[:8]
        headers["Content-Disposition"] = f'attachment; filename="manjutalk-{digest}.wav"'

    if body.format == "json":
        return JSONResponse(
            {
                "audio_base64": base64.b64encode(wav).decode(),
                "sample_rate": result.sample_rate,
                "duration": round(result.duration, 3),
                "reading": result.reading,
                "phones": [
                    {"phone": p.phone, "t": round(p.t_start, 4),
                     "dur": round(p.dur, 4), "f0": round(p.f0_start, 2),
                     "amp": round(p.amp, 3), "voiced": p.voiced, "devoiced": p.devoiced}
                    for p in result.utterance.phones
                ],
                "nuclei": result.utterance.nuclei,
                "accent_phrases": result.utterance.accent_phrases,
                "pitch": result.pitch_curve(),
                "waveform": _waveform_peaks(result.audio, 320),
            }
        )

    return Response(content=wav, media_type="audio/wav", headers=headers)


@app.post("/api/preview")
def api_preview(body: SynthIn) -> dict:
    """Compact metadata + waveform + pitch for the UI, audio as base64."""
    body.format = "json"
    resp = api_synthesize(body)
    return resp  # type: ignore[return-value]


def _waveform_peaks(audio: np.ndarray, buckets: int) -> list[float]:
    if audio.size == 0:
        return [0.0] * buckets
    idx = np.linspace(0, audio.size, buckets + 1).astype(int)
    out = []
    for i in range(buckets):
        chunk = audio[idx[i]:max(idx[i] + 1, idx[i + 1])]
        out.append(round(float(np.max(np.abs(chunk))), 4))
    return out


if STATIC.exists():
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC / "index.html")
