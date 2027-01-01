from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    postgres_user: str = "ytsystem"
    postgres_password: str = "ytsystem"
    postgres_db: str = "ytsystem"
    postgres_host: str = "postgres"
    postgres_port: int = 5432

    redis_url: str = "redis://redis:6379/0"

    # Dashboard operator credentials (spec 0001, dashboard/app/auth.py). Both
    # empty = the dashboard refuses every protected request (fail closed).
    dashboard_username: str = ""
    dashboard_password: str = ""
    # The address the owner opens the dashboard at, e.g. https://<host> - the daily token
    # check's alert links the renewal page with it (spec 0026). Empty = the page is named in text.
    dashboard_public_url: str = ""

    youtube_api_key: str = ""
    youtube_client_id: str = ""
    youtube_client_secret: str = ""
    youtube_refresh_token: str = ""
    youtube_daily_quota_units: int = 10_000
    # Routes every YouTube Data/Analytics API call through a dedicated
    # proxy instead of this VPS's own outbound IP - resilience/isolation
    # (this VPS also hosts other unrelated projects; a dedicated egress
    # path keeps this channel's API traffic independent of whatever else
    # happens to that IP). Empty string = direct connection (no proxy),
    # same as before. Format: "http://user:pass@host:port" (or
    # "socks5://..." if the `httpx[socks]` extra is installed).
    youtube_proxy_url: str = ""
    # Every long-form + Shorts upload gets auto-added here (uploader.py) -
    # Studio counts playlist traffic as its own source, and it's the only
    # thing chaining the channel's videos together right now; search/
    # suggested both need existing watch history a new channel doesn't have.
    youtube_playlist_id_all_episodes: str = ""

    # M2 production pipeline (config/models.yaml records which task uses which)
    anthropic_api_key: str = ""
    # Spec 0002 / ADR 0022. "anthropic" = every text request (generate,
    # generate_json) goes straight to Anthropic with claude_text_model, under
    # the monthly cap below - never to the free-model proxy or build.nvidia.com,
    # whatever anthropic_base_url / nvidia_api_key say. "legacy" = the routed /
    # NIM behaviour documented below, unchanged. Vision is NOT switched by
    # this (spec 0005): it keeps following anthropic_base_url.
    text_provider: Literal["legacy", "anthropic", "claude_code"] = "legacy"  # anything else fails at startup
    claude_text_model: str = "claude-haiku-5-5"
    # Spec 0032: writes and checks drawn scenes, on the same subscription key, allowance and pause.
    claude_scene_model: Literal["claude-sonnet-5-6", "claude-opus-5-6", "claude-haiku-5-5"] = "claude-sonnet-5-6"
    claude_scene_request_ceiling: int = 70  # past this many requests in a UTC day nothing is drawn: the rest is for the other stages
    scene_render_url: str = "http://scene_render:8200"
    scene_render_timeout_s: float = 420.0  # above the renderer's own limit for the longest scene
    scene_draw_budget_s: float = 1800.0  # nothing new is started for drawn scenes after this long in one video
    # Spec 0003 / ADR 0023. "claude_code" = every text request goes to the
    # claude_text service, which runs the unmodified Claude Code CLI on the
    # owner's subscription (CLAUDE_CODE_OAUTH_TOKEN from `claude setup-token`).
    # That host must not carry ANTHROPIC_API_KEY: in -p mode an API key
    # silently replaces the subscription (claude_text refuses to start).
    claude_text_url: str = "http://claude_text:8100"
    claude_code_oauth_token: str = ""
    # Spec 0031: optional; used while Claude refuses the first one (services/claude_text/keys.py).
    claude_code_oauth_token_2: str = ""
    claude_daily_request_cap: int = 100      # attempts per UTC day, all services
    claude_max_concurrent: int = 1           # CLI runs at the same time, system-wide - keep 1 (B-11)
    claude_call_timeout_s: float = 120.0     # one CLI run; past it the process is killed
    # Spec 0010 (B-19): the most a single request may ask for (asset_gen's scene breakdown; script_gen since spec 0027).
    claude_call_timeout_max_s: float = 360.0

    # Spec 0011 (owner, 2026-12-08): per active channel, one video in
    # production at a time; at most 2 reach review per UTC day; nothing new
    # starts while 2 wait for the owner (in review, or approved and not uploaded).
    production_in_flight_limit: int = 1
    daily_review_limit: int = 2
    waiting_review_limit: int = 2
    # Spec 0015: on a channel with a publishing calendar, nothing new starts while this many
    # long-form videos are on YouTube with a publish time still ahead (about a week of slots).
    scheduled_ahead_limit: int = 3
    # Spec 0016 (B-26): every publish slot the uploader picks is at least this many minutes after
    # the moment it is picked, so an upload that finishes after a too-close slot is never
    # published at once. 0 = strictly after now; outside 0-1440 the services refuse to start.
    publish_lead_minutes: int = Field(60, ge=0, le=1440)
    # A client's wait for its turn + the run: two attempts (2 x 140 s) fit in arq's
    # default 300 s job_timeout, so the retry still happens inside the job (review r1, M-1).
    claude_wait_timeout_s: float = 140.0
    # Hard monthly ceiling for the anthropic text path, in USD (UTC month).
    # Telegram alert at 70%; at the ceiling new text requests are refused.
    anthropic_monthly_cap_usd: float = 15.0
    # Thumbnail focal images (spec 0023, ADR 0024): one paid image model behind
    # shared/image_client.py. IMAGE_QUALITY applies to openai (low|medium|high);
    # gemini always asks for a 1K image. Hard monthly ceiling in USD (UTC month):
    # past it a variant is made as a fallback composition, never a stop.
    image_provider: str = "gemini"
    image_model: str = "gemini-3.1-flash-lite-image"
    image_quality: str = "medium"
    gemini_api_key: str = ""
    openai_api_key: str = ""
    image_monthly_cap_usd: float = 10.0
    # Routes text-only LLM calls (generate/generate_json - idea_gen,
    # script_gen, metadata_gen, asset_gen's breakdown, thumbnail_gen,
    # performance_analyzer, platform_watcher) through a self-hosted
    # free-claude-code proxy instead of paying for Anthropic credit.
    # Empty = direct to Anthropic (unchanged default). Vision calls
    # (generate_json_vision - asset_gen's relevance check, quality_gate's
    # edit-coherence check) always go direct to Anthropic regardless of
    # this setting - found 2026-08-18: no free/cheap vision-capable model
    # tested through the proxy (2 free OpenRouter vision models, one paid
    # Gemini) reliably honored the json_schema structured-output
    # constraint together with image input, they all silently returned
    # prose instead of JSON. Groq (currently the only provider configured
    # with real json_schema support) has no vision models at all.
    anthropic_base_url: str = ""
    # The proxy's own auth token (fcc-codex --print-proxy-auth-token),
    # NOT a real Anthropic key - deliberately separate from
    # anthropic_api_key so the vision client (always real Anthropic, see
    # above) keeps working even once this is set. Ignored when
    # anthropic_base_url is empty.
    anthropic_proxy_api_key: str = ""
    # Real model ID when anthropic_base_url is set - free-claude-code's
    # proxy needs its own "anthropic/<provider>/<model>" ID format, not a
    # real Anthropic model name. Ignored when anthropic_base_url is empty.
    anthropic_text_model: str = "claude-opus-4-8"
    # Same idea for generate_json_vision (asset_gen's relevance check,
    # quality_gate's edit-coherence check) - only meaningful once
    # anthropic_base_url is set. Found 2026-08-19: nvidia's free
    # nemotron-nano-12b-v2-vl reliably follows the same drop-schema +
    # fenced-json-block prompting generate_json uses once the *schema
    # itself* stopped being sent - earlier vision tests that still passed
    # output_config all failed to honor it, same as the text-only case.
    # Found 2026-08-24/25, in order: meta/llama-3.2-11b-vision-instruct
    # hard-rejects any request with >1 image ("At most 1 image(s) may be
    # provided"); swapping to the 90b variant of the SAME model (8x the
    # params) hit the identical rejection - it's a NIM serving-config
    # limit on how that model family is deployed, not something a
    # bigger model in the same family gets past. Tried routing around it
    # via real Anthropic (force_direct) - reverted, the account has no
    # credit and the explicit decision is free/NIM models only, not a
    # paid key for this - queried the proxy's own /v1/models catalog
    # (only ~9 of NVIDIA's public NIM vision models are actually mirrored
    # here - most promising candidates from a broader NIM catalog search,
    # e.g. Llama 4 Scout/Maverick, Qwen3.6/3.5, nvidia/vila, either 404
    # or 410 through THIS proxy specifically) and live-tested every one
    # that was: nvidia/nemotron-nano-12b-v2-vl is the only one that
    # genuinely accepts multiple images - confirmed live with real
    # coherence frames at 3, 6, and 7 images; inconsistent (not a hard
    # wall) at 8, hence pairing this with quality_gate's own
    # COHERENCE_FRAME_COUNT drop to 6. This is the value that actually
    # needs to reach the container - if ANTHROPIC_VISION_MODEL is also
    # set in the deploy environment (Dokploy resets that from its own
    # panel-stored config on every deploy, independent of this file -
    # found live 2026-08-25, repeatedly), that env var wins over this
    # default and must be updated there too.
    anthropic_vision_model: str = "anthropic/nvidia_nim/nvidia/nemotron-nano-12b-v2-vl"

    # ── build.nvidia.com, called directly (shared/nvidia_client.py) ───────
    # A free nvapi- key from https://build.nvidia.com/settings/api-keys.
    # Set it and the direct models below become the first links in the
    # model chain, ahead of the proxy ones; leave it blank and they are
    # filtered out, leaving behaviour exactly as it was.
    #
    # The point is a second, independent transport. Everything used to go
    # through one free-claude-code proxy, and on 2026-09-02 the model it
    # was pointed at had an empty balance, so every call in every service
    # started with a guaranteed 402.
    nvidia_api_key: str = ""
    nvidia_base_url: str = ""   # blank = shared/nvidia_client.py's default
    # Verified in the sibling coach-app repo on 2026-08-30: clean output,
    # ~1-11s per call with thinking disabled. Also tried there and
    # rejected: deepseek-v4-pro/flash on this endpoint time out at 55s+,
    # despite being free - which is why the free deepseek NVIDIA offers is
    # deliberately not the default here.
    nvidia_text_model: str = "nvidia/nemotron-3-super-120b-a12b"
    # This setting used to be a single model, left empty on purpose:
    # measured 2026-09-02, direct vision took 175.8s a call against the
    # proxy's 114.4s, because both landed on the same overloaded NIM 90b
    # deployment - direct bought no independence, only latency. That is
    # still true of the 90b (it timed out at 180s on 2026-09-07 and is
    # dropped below); it is not true of the smaller models, which answer
    # in seconds. Hence a list rather than one entry.
    # Vision chain, best-first, comma-separated so it moves without a
    # deploy. SHIPS EMPTY, and that is a measurement, not an oversight.
    #
    # Benchmarked on this box 2026-09-07 the only way that settles it:
    # every candidate judged real scene frames from finished videos, each
    # frame asked twice - once against its own narration (correct answer
    # PASS) and once against a narration from a different video (correct
    # answer FAIL). A model that simply always says one thing scores ~50%
    # and the yes-rate exposes it, which is exactly what happened:
    #
    #   meta/llama-3.2-11b-vision      4/8 correct, 4/8 yes, 1.8s
    #       A coin flip. One of its stated reasons was the sentence
    #       "The named company is never the test." - a line copied
    #       straight out of the system prompt, not a judgment about the
    #       image. Also caps at ONE image per request (see
    #       nvidia_vision_multi_image_models).
    #   nvidia/nemotron-3-nano-omni-30b   13/21 correct but only 2/21 yes
    #       Scores above chance purely by rejecting nearly everything.
    #       Its "correct" answers are the mismatched pairs, which it gets
    #       for free. Leading a relevance check with this sends every
    #       scene to AI generation, which drives ai_visual_ratio into
    #       quality_gate's ceiling - it manufactures the exact rejections
    #       it is supposed to prevent.
    #   moonshotai/kimi-k3             429 rate-limited on the free tier,
    #       and 39.9s when it did answer.
    #   meta/llama-3.2-90b-vision      180s, timed out, twice.
    #   google/gemma-4-31b-it          in the catalogue, never answered:
    #       180s timeout on two consecutive attempts.
    #   google/gemma-3-12b-it, microsoft/phi-3-vision-128k-instruct,
    #   nvidia/cosmos-reason2-8b, nvidia/vila, moonshotai/kimi-k2.6,
    #   google/paligemma             404 - listed but not served.
    #
    # That is the whole vision-capable half of the direct catalogue. The
    # proxy side is no better: both OpenRouter entries return 402 on an
    # empty balance, and the proxy's own 11b managed 1/3 correct with 3
    # of 6 calls failing outright (no JSON, then a timeout).
    #
    # So: the machinery below takes a LIST rather than one model, because
    # the failure that started this - one endpoint having a bad day taking
    # out the whole check - is real and recurring. But nothing measured
    # today has earned a place in it. Add a model here the moment one
    # passes the benchmark above; leaving it empty keeps behaviour
    # exactly as it is rather than putting a random number generator in
    # front of every candidate.
    nvidia_vision_models: str = ""
    # Which of the models above can be sent more than one image.
    #
    # quality_gate's edit-coherence check sends six frames at once, and
    # most of these endpoints refuse that outright:
    # meta/llama-3.2-11b-vision-instruct answers "At most 1 image(s) may
    # be provided in one prompt" - re-confirmed live 2026-09-07, and the
    # 90b variant of the same family does it too, so it is a NIM serving
    # limit rather than a small-model limitation.
    #
    # Leaving a single-image model at the front of a six-image call is
    # only a wasted round trip (it fails in ~0.5s), but it is a
    # guaranteed one on every such call, and it buries the real error
    # behind a noisy one in the logs. Listed models are used for
    # multi-image calls; everything else is skipped for those and still
    # leads for single-image ones.
    nvidia_vision_multi_image_models: str = "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning"

    # NIM chat_template_kwargs. Off, these models reason for 25s+ and leak
    # the chain-of-thought into the reply - fatal here, because every
    # reply is parsed as JSON.
    nvidia_disable_thinking: bool = True
    nvidia_temperature: float = 0.3
    # The SDK default is 10 minutes, long enough for one hung call to blow
    # an arq job_timeout by itself.
    nvidia_timeout: float = 120.0
    # Magpie TTS, hosted free on the same nvapi- key (shared/nvidia_tts.py).
    # Primary as of 2026-09-02 by explicit decision: ElevenLabs is metered
    # and kept hitting 0 credits mid-pipeline, which is a hard stop -
    # narration is the one asset nothing else can substitute for. The
    # channel voice changes with this; that was the accepted trade.
    nvidia_tts_voice: str = "Magpie-Multilingual.EN-US.Jason"
    # Spec 0004 / ADR 0022: "kokoro" = every narration line is spoken by the
    # self-hosted kokoro service in the channel's own voice (tts_voice_id holds
    # a Kokoro id, e.g. am_michael) - never Magpie or ElevenLabs, whatever keys
    # are set. "legacy" = Magpie when an NVIDIA key is set, else ElevenLabs.
    tts_provider: Literal["legacy", "kokoro"] = "legacy"  # anything else fails at startup
    kokoro_url: str = "http://kokoro:8880"
    # Spec 0005: "claude_code" = vision calls go to Claude Haiku through the
    # claude_text service (owner's subscription), never build.nvidia.com or the
    # proxy; the stock-relevance check is then always skipped. The edit-coherence
    # check runs only when switched on AND a passing benchmark for
    # claude_text_model is kept in config/benchmarks/ (shared/vision_benchmark.py).
    vision_provider: Literal["legacy", "claude_code"] = "legacy"  # anything else fails at startup
    coherence_check_enabled: bool = False
    kokoro_timeout_s: float = 600.0  # one narration line on CPU; long lines are split server-side
    nvidia_tts_function_id: str = ""   # blank = shared/nvidia_tts.py's default

    # Ops lever for when every vision provider is down or crawling.
    # asset_gen checks each stock candidate against the narration with a
    # vision model (~6 candidates x 15-25 scenes per video). On 2026-09-02
    # every model in the chain was unusable at once - the configured 11b
    # returned prose instead of JSON, the 90b 502'd, both OpenRouter
    # entries 402'd on an empty balance, and direct NVIDIA answered but
    # took 45-170s per call. Scenes dropped to ~12 minutes each: 6-9 hours
    # for one video against a 3h job_timeout, so nothing shipped at all.
    #
    # Set true and stock candidates are accepted without a check - the
    # same degradation the circuit breaker already performs when the
    # provider errors outright (see _safe_check_relevance: rejecting them
    # all instead would push ai_visual_ratio to ~1.0 and fail
    # quality_gate, shipping nothing). The breaker only trips on hard
    # failures, which is why a provider that is merely crawling needs
    # this separate switch.
    #
    # Visuals may not match their narration while this is on. Every video
    # still passes a human review gate before upload, which is what makes
    # the trade acceptable - turn it back off once vision recovers.
    #
    # Flipped to true 2026-09-07 and back to false on 2026-09-09.
    #
    # Turning it off is what started the chain that followed. With no
    # relevance check at selection time nothing looks at the picture
    # before it goes in the video, so quality_gate's coherence check
    # downstream began reporting "frames unrelated to their narration"
    # and "the edit feels templated" - which is exactly what this
    # check exists to prevent, and exactly the risk CLAUDE.md section 2
    # is built around.
    #
    # The measurement below still stands and is not the point: a weak
    # judge is a reason to improve the judge, not to remove the only
    # thing looking at the visuals. The 429 storm it caused is fixed at
    # its own cause instead - see STOCK_CANDIDATES_PER_QUERY.
    #
    # Original note, kept because the measurement is real:
    #
    # Measured against real frames from finished videos, each asked
    # against its own narration and against another video's (see
    # nvidia_vision_models for the full table): the model this check
    # actually runs on in production - llama-3.2-11b-vision - scored 4/8
    # direct and 1/3 through the proxy, with half its routed calls
    # failing outright. That is a coin flip. One of its stated reasons
    # was a sentence lifted verbatim from the system prompt.
    #
    # A random judge is not a weak safeguard, it is a cost. Roughly half
    # of genuinely matching stock gets rejected, each rejection sends
    # that scene to AI generation, and enough of those push
    # ai_visual_ratio into quality_gate's ceiling - so the check meant to
    # protect quality became a generator of rejected videos. Turning it
    # off also removes ~40 vision calls per video from asset_gen.
    #
    # The stock is not unfiltered without it: the per-channel scene
    # prompts choose the search query, and that is what actually fixed
    # the visuals (ai_visual_ratio 0.58 -> 0.03-0.15 on delta_ledger came
    # from filmable-scene queries, not from this check).
    #
    # Set this back to false the moment a vision model passes the
    # benchmark in nvidia_vision_models' comment.
    # How many times a video that fails quality_gate's edit-coherence
    # check is sent back for fresh visuals before it simply goes to human
    # review carrying the warning.
    #
    # Set to 0 on 2026-09-08 and put back to 2 on 2026-09-09.
    #
    # The reasoning for 0 was throughput: each re-source is a re-render
    # and a re-analysis against a single slot. What it missed is what
    # this gate is for. The verdicts it was skipping said "frames
    # unrelated to their narration" and "the edit feels templated" -
    # which is CLAUDE.md section 2's inauthentic-content risk stated in
    # the gate's own words, not a cosmetic complaint. A gate that costs
    # hours and catches that is doing its job; the answer is to fix the
    # visuals, not to stop asking.
    # Original note, kept because the cost is real:
    # Each re-source costs a full cycle - re-source, re-render, re-analyse
    # - and quality_gate runs one job at a time, so two rounds is roughly
    # six hours of the only analysis slot there is. Measured that day: 43
    # videos reached ASSEMBLED in 72 hours and exactly 1 got past it; of
    # the 15 waiting, 9 were carrying a failed coherence verdict and every
    # one of them was missing only its VidPulse score. Twelve analyses
    # succeeded in 24 hours and produced one PENDING_REVIEW, because they
    # were the same videos going round again.
    #
    # What tipped it: the judge doing the failing is the same family of
    # free vision models benchmarked that morning at coin-flip accuracy
    # (see nvidia_vision_models). Paying six hours of the pipeline's
    # scarcest resource on that verdict, when the video goes to a human
    # after two rounds anyway, buys nothing. At 0 the verdict is still
    # computed, recorded on the transition and in edit_coherence_passed,
    # and raised to the reviewer - it just no longer costs re-work.
    #
    # Raise it again once a vision model passes that benchmark.
    coherence_resource_attempts: int = 2

    asset_gen_skip_relevance: bool = False

    elevenlabs_api_key: str = ""
    kie_api_key: str = ""
    pixabay_api_key: str = ""

    # quality_gate: VidPulse is a separate sibling deployment on the same
    # VPS (docker.galipbadem.com:8001, its own repo/compose project) - no
    # shared auth, just a plain HTTP call between two containers on the
    # same box.
    vidpulse_api_base: str = "http://docker.galipbadem.com:8001"
    # Aligned with CLAUDE.md section 5.2's own >=70 pilot-quality
    # convention (already used for niche_analyzer's pass/fail bar) rather
    # than an arbitrary number - revisited 2026-07-28 against 4 real
    # Pulse Scores (72.2-86.8), all of which still clear 70.
    vidpulse_score_threshold: float = 70.0
    # Hook is CLAUDE.md's single most emphasized retention lever (the
    # "ilk 15 sn" hook goal) but is only 30% of the composite score - a
    # video could have a weak hook masked by strong other sub-scores and
    # still clear the aggregate threshold. Real observed hook_score range
    # across 4 samples (including 3 non-YTSystem reference videos) was
    # 62-72; this floor sits below that range with margin, catching a
    # genuinely weak hook without being stricter than what real content
    # actually scores.
    vidpulse_hook_score_floor: float = 55.0
    # quality_gate: reject if more than half the assembled video's runtime
    # is unedited AI-generated visuals (assembler-computed Video.ai_visual_ratio).
    # ~50% is the threshold cited across multiple 2026 creator-guide sources
    # on YouTube's inauthentic-content enforcement (docs/decisions/0019) - not an
    # official YouTube-published number, treat as a heuristic, not gospel.
    # Raised 0.5 -> 0.6 on 2026-09-03 by explicit decision, after the
    # stock-query fix pulled real ratios down to 0.09-0.46 and the one
    # video still above the old line sat at 0.55 with a VidPulse score of
    # 85.9. The 0.5 figure was never an official YouTube number - it is a
    # heuristic from 2026 creator-guide sources (docs/decisions/0019) - but it
    # is the guard against the inauthentic-content pattern in CLAUDE.md
    # section 2, so moving it does carry real policy risk, not just a
    # looser test. Worth revisiting if enforcement signals change.
    # Coherence-rejected videos older than this are left alone by the
    # scheduler's revival. Set to 2026-08-22 by explicit direction.
    #
    # It matters most for Delta Ledger, whose videos argue about dated
    # claims ("AMD said Zen 4 would arrive in Q1 2026") - re-cutting a
    # five-week-old one spends the same render and VidPulse slot as a
    # current story, on a story nobody is searching for any more. The
    # first revival pass, before this existed, pulled back videos from
    # 5 and 8 August.
    coherence_revive_created_after: str = "2026-08-22"

    ai_visual_ratio_max: float = 0.6

    # scheduler.self_heal_pipeline: ops alert when a video gets
    # re-triggered repeatedly with zero progress (a real bug, not a
    # transient failure - see STALE_ALERT_THRESHOLD). Reuses the sibling
    # YTMomoBobo project's Telegram bot rather than standing up a new
    # one - that pipeline is paused, the bot was sitting idle.
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    # Spec 0021: the public repository whose master merges the scorecard lists (GitHub's
    # unauthenticated commits API - no token, no cost). Empty = the list is not fetched.
    scorecard_github_repo: str = "Galipce/YTSystem"

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+asyncpg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


settings = Settings()
