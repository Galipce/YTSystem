# ADR 0024 — Gemini image model for thumbnail focal images, US$10 monthly cap

- Status: Accepted
- Date: 2026-12-14

## Context
Spec 0023 gives every long-form video three thumbnail variants built around one focal image that
belongs to the story. Our current thumbnails are a frame of the video's stock footage with a line
of text; the subject is often unrelated to the story. The images have to come from somewhere:

- Stock footage frames and Pixabay stills (free) rarely show the one object or scene a story turns
  on — that is the problem spec 0023 exists to fix.
- Free image models: Gemini's pricing page (checked 2026-12-14) lists image output as "not
  available" on the free tier for every image model; Kie.ai is out of scope (spec 0023); the
  NVIDIA build models used for text do not include an image model we have benchmarked.
- The owner's Google AI Pro subscription is a consumer plan; it does not cover Gemini API calls.
  The API needs its own AI Studio key on a billing-enabled account.

So the focal image is a paid component, which the cost principle (`docs/domain.md`) allows only
with an ADR and a cap. Spec 0023 named Gemini or OpenAI. Prices checked 2026-12-14:

| Provider / model | Size | List price per image |
|---|---|---|
| Gemini `gemini-3.1-flash-lite-image` (also `gemini-nano-banana-3`, `-2.1`) | 1K | US$0.0336 |
| Gemini `gemini-2.5-flash-image` (shuts down 2027-03-15) | 1K | US$0.039 |
| Gemini `gemini-3.1-flash-image` | 1K | US$0.067 |
| OpenAI `gpt-image-2` low / medium / high | 1536×1024 | US$0.005 / 0.041 / 0.165 |

## Decision
Thumbnail focal images come from **Gemini** (`IMAGE_PROVIDER=gemini`,
`IMAGE_MODEL=gemini-3.1-flash-lite-image`, a 1K 16:9 image) through `shared/image_client.py`, under
a hard monthly cap of **US$10** (`IMAGE_MONTHLY_CAP_USD`) kept by `shared/image_spend.py`. The
owner chose Gemini on 2026-12-14 without the planned side-by-side comparison (plan 0023,
Amendments A-1); the owner's sample approval before the deploy (spec 0023, requirement 9) is the
quality check.

## Consequences
- About US$0.036 per image with the prompt allowance → the cap buys about 280 images a month;
  2 long-form videos a day × 3 variants, one remake now and then, is about 190. Under the cap with
  room for retries. *Note 2026-12-17 (spec 0025):* one thumbnail per video now, at most one image
  each and none for the no-image designs — about 40-60 images a month.
- The cap is hard: a price is reserved before each request and refused if it would pass the cap;
  past it every variant is a fallback composition (no generated image), the owner gets one
  Telegram message a day, and production continues.
- A new paid account (Google Cloud billing) to watch. The owner's Google AI Pro plan includes
  Google Developer Program premium with Google Cloud credits (owner, 2026-12-14): attached to the
  billing account of the key's project they may cover this spend; the owner confirms in the
  billing console that the credits apply to the Gemini API. The cap holds either way. Google
  Flow and the AI Studio web limits are interactive tools with no API the pipeline can call; the
  Antigravity CLI is a coding agent, not an image API (owner asked, 2026-12-14). Image spend is
  shown next to the Anthropic spend on the dashboard home page and alerts at 70 % like it.
- The OpenAI path stays in the adapter, priced and tested, switched off: changing provider is a
  config change plus a key, not code.
- The image model never draws text, a real person or a logo (prompt guard, spec 0023 R-9); type is
  set by our renderer, real people only come from licensed Commons photos.

## Alternatives considered
- **OpenAI `gpt-image-2` medium** (US$0.041): slightly dearer at the quality that compares; the
  owner preferred one Google account. Kept switchable.
- **OpenAI `gpt-image-2` low** (US$0.005): cheapest, but low quality is meant for drafts; not
  tested against a focal-image brief. A candidate if the cap ever binds.
- **No generated image** (fallback compositions only — shapes, numbers, charts, licensed photos):
  free, and it is what the system makes when the image service is down; on its own it cannot
  show a symbolic scene, which is Mind Patterns' whole style.

## Revisit triggers
- The owner rejects the Gemini samples (spec 0023, requirement 9) → compare with OpenAI.
- The cap is reached two months running, or a price change moves an image above US$0.05.
- `gemini-3.1-flash-lite-image` is deprecated or Gemini opens a free tier for image output.
