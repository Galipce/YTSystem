"""Listening samples of the Kokoro voices, so the owner can choose each
channel's voice (spec 0004, requirement 7). Needs no database.

Writes <voice>.wav for every official American / British English voice
(shared/kokoro_tts.OFFICIAL_VOICES) the kokoro service knows, all speaking
the same text.

Run on the server:
  docker compose run --rm --no-deps dashboard python -m scripts.kokoro_samples
  ... --voice am_michael --voice bf_emma   # only these
  ... --out data/voice_samples            # default; on the server's data disk
"""

import argparse
import asyncio
import sys
from pathlib import Path

from shared import kokoro_tts

SAMPLE_TEXT = (
    "Most people think procrastination is a time problem. It isn't. It's an emotion problem: "
    "we put things off to escape how a task makes us feel, not because we lack the hours. "
    "Here's what the research actually says - and three small changes that work."
)
DEFAULT_OUT = Path("data/voice_samples")


async def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--voice", action="append", default=[], help="only this voice (repeatable)")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="folder for the .wav files")
    args = parser.parse_args(argv)

    tts = kokoro_tts.KokoroTTS()
    try:
        known = [v for v in await tts.voices() if v in kokoro_tts.OFFICIAL_VOICES]
    except kokoro_tts.KokoroUnavailable as exc:
        print(f"kokoro service unreachable - nothing written ({exc})")
        return 1

    unknown = [v for v in args.voice if v not in known]
    if unknown:
        print(f"unknown voice(s): {', '.join(unknown)} - nothing written. Known English voices: {', '.join(known)}")
        return 1
    chosen = args.voice or known

    # Speak everything first, write only when every voice answered: a run that
    # fails halfway leaves no half-filled folder behind.
    audio: dict[str, bytes] = {}
    try:
        for voice in chosen:
            audio[voice] = await tts.synthesize(SAMPLE_TEXT, voice_id=voice)
            print(f"spoke {voice}")
    except kokoro_tts.KokoroUnavailable as exc:
        print(f"kokoro service unreachable - nothing written ({exc})")
        return 1

    args.out.mkdir(parents=True, exist_ok=True)
    for voice, data in audio.items():
        (args.out / f"{voice}.{kokoro_tts.AUDIO_EXT}").write_bytes(data)
    print(f"wrote {len(audio)} samples to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
