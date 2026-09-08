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
# Magpie's own ceiling is 400, but it measures the text AFTER its own
# normalisation, not the string we send. Found live 2026-09-07: chunks
# capped at exactly 400 came back as
# "Input sentence is longer than maximum sequence length: 406 > 400" -
# fourteen times, each one a failed scene.
#
# Six characters was the overhead on that particular text; it is not a
# constant. Normalisation expands numbers, currency and abbreviations
# into words ("$5,000" -> "five thousand dollars"), so the gap scales
# with how much of that a line contains. 320 leaves 20% of headroom,
# which covers a heavily numeric sentence rather than just the one that
# happened to fail.
MAX_CHARS = 320

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def _halve(text: str) -> list[str]:
    """Split a piece into two on a word boundary near the middle.

    Returns [] when there is nothing left to split - a single word - so
    the caller stops recursing and reports the real error instead of
    looping.
    """
    words = text.split()
    if len(words) < 2:
        return []
    mid = len(words) // 2
    return [" ".join(words[:mid]), " ".join(words[mid:])]


def _chunks(text: str, limit: int = MAX_CHARS) -> list[str]:
    """Split narration into pieces the model will accept.

    Sentence boundaries first, so the seam between two synthesised pieces
    falls where a reader would pause anyway; then whitespace; then a hard
    cut, for the pathological case of a single token over the limit.

    The post-condition is checked rather than assumed: the first version
    of this returned an empty chunk and an unsplit 450-character one, and
    the empty went to the model as a request. Every returned piece is
    non-empty and within the limit, and the words are exactly the input's.
    """
    text = " ".join(text.split())
    if not text:
        return []
    if len(text) <= limit:
        return [text]

    def hard(piece: str) -> list[str]:
        return [piece[i:i + limit] for i in range(0, len(piece), limit)]

    # sentence -> word -> hard, each level only for what is still too long
    pieces: list[str] = []
    for sentence in _SENTENCE_END.split(text):
        if not sentence:
            continue
        if len(sentence) <= limit:
            pieces.append(sentence)
            continue
        line = ""
        for word in sentence.split():
            candidate = f"{line} {word}".strip()
            if len(candidate) <= limit:
                line = candidate
                continue
            if line:
                pieces.append(line)
            line = word if len(word) <= limit else ""
            if len(word) > limit:
                pieces.extend(hard(word))
        if line:
            pieces.append(line)

    # pack neighbours back together where they fit, so a run of short
    # sentences is not one request each
    out: list[str] = []
    for piece in pieces:
        if out and len(out[-1]) + len(piece) + 1 <= limit:
            out[-1] = f"{out[-1]} {piece}"
        else:
            out.append(piece)

    assert all(0 < len(c) <= limit for c in out), [len(c) for c in out]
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

    # Magpie's "maximum sequence length" is not measured in characters.
    # Chunks capped at 305 characters were still rejected with
    # "406 > 400" - the same 406 every time, for the same line - so the
    # model counts its own units (phonemes/tokens) after normalising the
    # text, and no character cap can predict that ratio: it moves with
    # how many numbers, symbols and abbreviations a line contains.
    #
    # So stop guessing and use what the server tells us. When it says a
    # piece is too long, split that piece and retry the halves. The cap
    # in MAX_CHARS stays as a cheap first pass that keeps this rare.
    TOO_LONG_MARKER = "maximum sequence length"
    MAX_SPLIT_DEPTH = 4

    def _synthesize_piece(self, piece: str, voice: str, depth: int = 0) -> bytes:
        import riva.client

        try:
            response = self._service.synthesize(
                text=piece,
                voice_name=voice or None,
                language_code="en-US",
                sample_rate_hz=SAMPLE_RATE_HZ,
                encoding=riva.client.AudioEncoding.LINEAR_PCM,
            )
        except Exception as exc:
            # grpc's own errors carry a live channel object, and that
            # holds an RLock. Letting one propagate out of the job made
            # arq fail on "cannot pickle '_thread.RLock' object" while
            # serialising the result - so the real failure never reached
            # the job record at all, and only a serialisation error did.
            message = str(exc)
            halves = _halve(piece)
            if self.TOO_LONG_MARKER in message and depth < self.MAX_SPLIT_DEPTH and halves:
                logger.info(
                    "nvidia_tts: %d-char piece rejected as too long, splitting (depth %d)",
                    len(piece), depth + 1,
                )
                return b"".join(self._synthesize_piece(h, voice, depth + 1) for h in halves)
            raise RuntimeError(f"NVIDIA TTS failed: {message}") from None

        if not response.audio:
            raise RuntimeError("NVIDIA TTS returned no audio")
        return response.audio

    def _synthesize_blocking(self, text: str, voice: str) -> bytes:
        import riva.client

        if self._service is None:
            self._service = self._connect()

        pieces = _chunks(text)
        if not pieces:
            raise RuntimeError("nothing to synthesize")

        pcm = b""
        for piece in pieces:
            pcm += self._synthesize_piece(piece, voice)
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
