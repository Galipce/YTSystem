"""NVIDIA Magpie TTS, called through NVIDIA's hosted Riva endpoint.

ElevenLabs is metered and kept running out mid-pipeline: on 2026-09-02 the
account hit 0 credits with six Delta videos waiting, and asset_gen died on
TTSQuotaExceeded for every one of them - a hard stop with no workaround,
because narration is the one asset nothing else can substitute.

NVIDIA hosts Magpie TTS free on the same `nvapi-` key this repo already
uses for text and vision (shared/nvidia_client.py). Verified live on
2026-09-02 against the real endpoint: three voices synthesised a
two-sentence line in 3.9-5.3s for ~10s of 44.1kHz mono audio, RMS ~1200
across the whole file and the same in the middle, so it is continuous
speech rather than silence or a truncated clip.

Two things differ from the ElevenLabs client and are handled here:
transport (gRPC, and blocking, so it runs in a thread) and format (Riva
returns raw PCM, wrapped into a WAV container below - there is no ffmpeg
in the asset_gen image to transcode with, and callers name the file from
`AUDIO_EXT` so the extension stays honest).
"""

import asyncio
import io
import logging
import re
import wave

from shared.config import settings

logger = logging.getLogger(__name__)

# Riva returns LINEAR_PCM; this module wraps it in a WAV container rather
# than mislabelling it .mp3. Callers use this for the filename.
AUDIO_EXT = "wav"

SAMPLE_RATE_HZ = 44100
CHANNELS = 1
SAMPLE_WIDTH_BYTES = 2   # 16-bit PCM

# NVIDIA Cloud Functions' hosted TTS function. Overridable because NVIDIA
# rotates these when a model is superseded, and a stale id fails every
# call with an opaque gRPC error rather than anything that names the id.
DEFAULT_FUNCTION_ID = "877104f7-e885-42b9-8de8-f6e4c6303969"
GRPC_URI = "grpc.nvcf.nvidia.com:443"


def configured() -> bool:
    return bool(settings.nvidia_api_key)


# Magpie rejects anything longer outright: "Input sentence is longer than
# maximum sequence length: 406 > 400". One 406-character narration line
# killed a whole asset_gen job on 2026-09-04, taking every scene already
# built with it, because the gRPC error propagated straight out.
MAX_CHARS = 400

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def _chunks(text: str, limit: int = MAX_CHARS) -> list[str]:
    """Split narration into pieces the model will accept.

    Sentence boundaries first, so the seam between two synthesised pieces
    falls where a reader would pause anyway. A single sentence over the
    limit is split on whitespace instead - awkward, but audible speech
    beats a failed scene.
    """
    text = text.strip()
    if len(text) <= limit:
        return [text] if text else []

    out: list[str] = []
    current = ""
    for part in _SENTENCE_END.split(text):
        if len(part) > limit:
            if current:
                out.append(current)
                current = ""
            words, line = part.split(), ""
            for word in words:
                if len(line) + len(word) + 1 > limit:
                    out.append(line)
                    line = word
                else:
                    line = f"{line} {word}".strip()
            if line:
                current = line
            continue
        if len(current) + len(part) + 1 > limit:
            out.append(current)
            current = part
        else:
            current = f"{current} {part}".strip()
    if current:
        out.append(current)
    return out


def _to_wav(pcm: bytes) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as out:
        out.setnchannels(CHANNELS)
        out.setsampwidth(SAMPLE_WIDTH_BYTES)
        out.setframerate(SAMPLE_RATE_HZ)
        out.writeframes(pcm)
    return buf.getvalue()


class NvidiaTTS:
    """Same contract as TTSClient.synthesize: text in, audio bytes out."""

    def __init__(self) -> None:
        self._service = None

    def _connect(self):
        # Imported lazily so a deployment without the key never needs the
        # riva dependency, matching shared/nvidia_client.py.
        import riva.client

        auth = riva.client.Auth(
            uri=GRPC_URI,
            use_ssl=True,
            metadata_args=[
                ["function-id", settings.nvidia_tts_function_id or DEFAULT_FUNCTION_ID],
                ["authorization", f"Bearer {settings.nvidia_api_key}"],
            ],
        )
        return riva.client.SpeechSynthesisService(auth)

    def _synthesize_blocking(self, text: str, voice: str) -> bytes:
        import riva.client

        if self._service is None:
            self._service = self._connect()

        pieces = _chunks(text)
        if not pieces:
            raise RuntimeError("nothing to synthesize")

        pcm = b""
        for piece in pieces:
            response = self._service.synthesize(
                text=piece,
                voice_name=voice or None,
                language_code="en-US",
                sample_rate_hz=SAMPLE_RATE_HZ,
                encoding=riva.client.AudioEncoding.LINEAR_PCM,
            )
            if not response.audio:
                raise RuntimeError("NVIDIA TTS returned no audio")
            pcm += response.audio
        # One WAV header over the joined PCM - concatenating whole WAV
        # files instead would leave a header mid-stream that decoders read
        # as garbage.
        return _to_wav(pcm)

    async def synthesize(self, text: str, voice_id: str = "") -> bytes:
        """The riva client is synchronous gRPC.

        Run in a worker thread: asset_gen synthesises a scene at a time
        inside an arq event loop that is also driving Pixabay searches and
        vision calls, and a blocking gRPC round trip would stall all of
        them for the duration.
        """
        voice = voice_id if voice_id.startswith("Magpie") else settings.nvidia_tts_voice
        return await asyncio.to_thread(self._synthesize_blocking, text, voice)
