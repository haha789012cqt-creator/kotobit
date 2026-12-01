import asyncio
import hashlib
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import TypedDict
from weakref import WeakValueDictionary

from .config import get_settings
from .media_storage import capacity_errors, media_write, require_media_space

VOICE_PRESETS = {
    "en": ["en-US-AriaNeural", "en-US-GuyNeural", "en-GB-SoniaNeural", "en-GB-RyanNeural"],
    "ja": ["ja-JP-NanamiNeural", "ja-JP-KeitaNeural"],
}
_LOCKS: WeakValueDictionary[tuple[asyncio.AbstractEventLoop, Path], asyncio.Lock] = WeakValueDictionary()


class SpeechResult(TypedDict):
    audio_url: str
    cached: bool
    voice: str


class SpeechError(RuntimeError):
    pass


class TransientSpeechError(SpeechError):
    pass


def _append_audio(path: Path, data: bytes) -> None:
    with media_write(get_settings().DATA_DIR, len(data)), path.open("r+b") as output:
        output.seek(0, 2)
        output.write(data)


async def _store_chunk(path: Path, data: bytes) -> None:
    write = asyncio.create_task(asyncio.to_thread(_append_audio, path, data))
    try:
        await asyncio.shield(write)
    except asyncio.CancelledError:
        # Finish the local write before the caller truncates or removes this temporary file.
        await write
        raise


async def _save_audio(text: str, voice: str, path: Path) -> None:
    from aiohttp import ClientError, ClientResponseError
    from edge_tts import Communicate
    from edge_tts.exceptions import NoAudioReceived, UnexpectedResponse, WebSocketError

    try:
        communicator = Communicate(text, voice=voice)
        async with asyncio.timeout(20):
            pending = bytearray()
            async for message in communicator.stream():
                if message["type"] != "audio":
                    continue
                pending.extend(message["data"])
                if len(pending) >= 64 * 1024:
                    await _store_chunk(path, bytes(pending))
                    pending.clear()
            if pending:
                await _store_chunk(path, bytes(pending))
    except ClientResponseError as exc:
        if exc.status in (408, 429) or exc.status >= 500:
            raise TransientSpeechError("Upstream temporarily unavailable") from exc
        raise SpeechError("Upstream rejected synthesis") from exc
    except (ClientError, NoAudioReceived, UnexpectedResponse, WebSocketError, TimeoutError) as exc:
        raise TransientSpeechError("Upstream temporarily unavailable") from exc


async def synthesize_speech(text: str, lang: str, voice: str | None = None) -> SpeechResult:
    if lang not in VOICE_PRESETS or not text.strip():
        raise ValueError("Synthesis requires text and a supported language")
    settings = get_settings()
    selected_voice = voice or (settings.TTS_VOICE_EN if lang == "en" else settings.TTS_VOICE_JA)
    identity = json.dumps([lang, selected_voice, text], ensure_ascii=False).encode("utf-8")
    digest = hashlib.sha1(identity, usedforsecurity=False).hexdigest()
    relative = Path("tts") / digest[:2] / f"{digest}.mp3"
    target = settings.DATA_DIR / "media" / relative
    audio_url = f"/media/{relative.as_posix()}"

    key = (asyncio.get_running_loop(), target)
    lock = _LOCKS.get(key)
    if lock is None:
        _LOCKS[key] = lock = asyncio.Lock()
    async with lock:
        if target.is_file() and target.stat().st_size > 0:
            return SpeechResult(audio_url=audio_url, cached=True, voice=selected_voice)
        with capacity_errors():
            require_media_space(settings.DATA_DIR, 1)
            target.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=target.parent, prefix=f"{digest}.", suffix=".tmp", delete=False) as file:
                temporary = Path(file.name)
            try:
                for attempt in range(2):
                    try:
                        temporary.write_bytes(b"")
                        await _save_audio(text, selected_voice, temporary)
                        if temporary.stat().st_size == 0:
                            raise TransientSpeechError("Upstream returned no audio")
                        require_media_space(settings.DATA_DIR, 0)
                        temporary.replace(target)
                        break
                    except (TransientSpeechError, TimeoutError, ConnectionError):
                        if attempt == 1:
                            raise
                        await asyncio.sleep(0.2)
            finally:
                temporary.unlink(missing_ok=True)
    return SpeechResult(audio_url=audio_url, cached=False, voice=selected_voice)
