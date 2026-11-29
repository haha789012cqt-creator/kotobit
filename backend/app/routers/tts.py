import logging

from fastapi import APIRouter, Depends, HTTPException

from ..auth import require_permission
from ..schemas import SpeechRequest
from ..tts import VOICE_PRESETS, SpeechError, SpeechResult, synthesize_speech

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/tts", tags=["tts"], dependencies=[Depends(require_permission("vocab.read"))])


@router.post("")
async def tts(payload: SpeechRequest) -> SpeechResult:
    try:
        return await synthesize_speech(payload.text, payload.lang, payload.voice)
    except ValueError as exc:
        raise HTTPException(422, "Invalid text or voice") from exc
    except (SpeechError, ImportError, TimeoutError, ConnectionError) as exc:
        logger.warning("Speech synthesis failed: %s", type(exc).__name__)
        raise HTTPException(502, "Speech synthesis is unavailable") from exc


@router.get("/voices")
def voices() -> dict[str, list[str]]:
    return VOICE_PRESETS
