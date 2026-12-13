"""Image-model comparison for thumbnail focal images (spec 0023, plan step 1, ADR 0024).

Sends the same six prompts (three per channel, in each channel's thumbnail style) to Gemini and
to OpenAI and writes every image, plus an index.html side by side with the price per image,
into --out - a folder OUTSIDE the repo (evidence policy). The owner compares and picks; the
pick, the prices checked that day and the cap go into docs/decisions/0024.

Costs real money (about 12 images, ~US$0.50). Keys come from GEMINI_API_KEY / OPENAI_API_KEY.
Run locally in the test image (no database there, so the spend is counted by this script and
printed, not written to the ledger):

  docker run --rm --env-file .env -v "$PWD:/app:ro" -v "$HOME/thumb-compare:/out" -w /app \\
      ytsystem-test python -m scripts.image_compare --out /out

Options: --gemini-model, --openai-model, --openai-quality (low|medium|high).
"""

import argparse
import asyncio
import html
import sys
from decimal import Decimal
from pathlib import Path

from shared.image_client import ImageClient, ImageUnavailable

# The guard every focal-image prompt carries (spec 0023, requirement 5; plan R-9).
GUARD = (
    "No text, no letters, no logos, no real people, no recognisable faces. "
    "An illustration, not a photograph; it must not look like a photo of a real event or place. "
    "Leave the right third calm and uncluttered. 16:9."
)

MIND_PATTERNS = (
    "Symbolic editorial illustration, flat shapes with soft grain, deep indigo and warm amber, "
    "one central figure or object that stands for a psychological idea, strong silhouette."
)
DELTA_LEDGER = (
    "Editorial news illustration, bold graphic style like a magazine cover, cream paper, "
    "black and signal red, one object that tells the business story, high contrast."
)

PROMPTS: list[tuple[str, str]] = [
    ("mind_patterns", f"{MIND_PATTERNS} A person holding a heavy key over a door that is already open (learned helplessness). {GUARD}"),
    ("mind_patterns", f"{MIND_PATTERNS} A brain-shaped hourglass whose sand flows upwards (time perception under stress). {GUARD}"),
    ("mind_patterns", f"{MIND_PATTERNS} A small figure standing in a spotlight that only it can see (the spotlight effect). {GUARD}"),
    ("delta_ledger", f"{DELTA_LEDGER} A smartphone chip split in half, one half glowing, one half cracked (a chipmaker losing its biggest customer). {GUARD}"),
    ("delta_ledger", f"{DELTA_LEDGER} A shopping cart rolling down a steep red arrow (falling retail sales). {GUARD}"),
    ("delta_ledger", f"{DELTA_LEDGER} A shipping container balanced on a thin rope over a gap (a fragile supply chain). {GUARD}"),
]


class CountingLedger:
    """Stands in for the database ledger on a local run: counts, never refuses below --budget."""

    def __init__(self, budget: Decimal):
        self.budget = budget
        self.total = Decimal("0")

    async def reserve(self, price: Decimal) -> Decimal:
        if self.total + price > self.budget:
            from shared.image_client import ImageCapReached

            raise ImageCapReached(f"--budget ${self.budget} reached")
        self.total += price
        return self.total

    async def refund(self, price: Decimal) -> None:
        self.total -= price


async def run(args) -> int:
    out = Path(args.out)
    if Path.cwd().resolve() in out.resolve().parents or out.resolve() == Path.cwd().resolve():
        print("--out must be outside the repo (evidence policy)", file=sys.stderr)
        return 2
    out.mkdir(parents=True, exist_ok=True)
    ledger = CountingLedger(Decimal(str(args.budget)))
    clients = {
        "gemini": ImageClient(provider="gemini", model=args.gemini_model, ledger=ledger),
        "openai": ImageClient(provider="openai", model=args.openai_model, quality=args.openai_quality, ledger=ledger),
    }
    rows = []
    for n, (channel, prompt) in enumerate(PROMPTS, start=1):
        cells = []
        for name, client in clients.items():
            path = out / f"{n:02d}-{channel}-{name}.png"
            try:
                path.write_bytes(await client.generate(prompt))
                cells.append(f'<td><img src="{path.name}" width="480"></td>')
                print(f"{path.name}: ok")
            except ImageUnavailable as exc:
                cells.append(f"<td>{html.escape(type(exc).__name__)}: {html.escape(str(exc)[:200])}</td>")
                print(f"{path.name}: {type(exc).__name__}: {exc}")
        rows.append(f"<tr><td>{n}. {channel}<br><small>{html.escape(prompt)}</small></td>{''.join(cells)}</tr>")

    head = "".join(
        f"<th>{name}: {c.model} ({c.quality}) - ${c.price} per image</th>" for name, c in clients.items()
    )
    (out / "index.html").write_text(
        "<!doctype html><meta charset=utf-8><title>Image model comparison</title>"
        f"<table border=1 cellpadding=6><tr><th>Prompt</th>{head}</tr>{''.join(rows)}</table>"
        f"<p>Spent (estimate, rounded up): ${ledger.total}</p>",
        encoding="utf-8",
    )
    print(f"spent ${ledger.total} - open {out / 'index.html'}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", required=True, help="output folder outside the repo")
    parser.add_argument("--gemini-model", default="gemini-3.1-flash-lite-image")
    parser.add_argument("--openai-model", default="gpt-image-2")
    parser.add_argument("--openai-quality", default="medium", choices=["low", "medium", "high"])
    parser.add_argument("--budget", type=float, default=2.0, help="stop above this many USD")
    return asyncio.run(run(parser.parse_args(argv)))


if __name__ == "__main__":
    sys.exit(main())
