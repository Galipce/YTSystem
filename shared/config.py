from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    postgres_user: str = "ytsystem"
    postgres_password: str = "ytsystem"
    postgres_db: str = "ytsystem"
    postgres_host: str = "postgres"
    postgres_port: int = 5432

    redis_url: str = "redis://redis:6379/0"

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
    # Empty on purpose: direct NVIDIA is NOT in the vision chain by default.
    # Measured on this box 2026-09-02, one relevance check on a real scene
    # image: 175.8s direct vs 114.4s through the proxy - both slow, because
    # both land on the same overloaded NIM 90b vision deployment, so direct
    # buys no independence here, only latency. asset_gen runs ~150 of these
    # per video against a 3h job_timeout, so leading the chain with a
    # transport that adds ~3 minutes per call before falling through is
    # strictly worse. Text is the opposite case and stays enabled: one call
    # per stage, measured at 7.1s, and it is the call whose failure stops
    # the pipeline outright. Set this to re-enable vision if NIM recovers.
    nvidia_vision_model: str = "meta/llama-3.2-11b-vision-instruct"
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
    # on YouTube's inauthentic-content enforcement (docs/adr/0019) - not an
    # official YouTube-published number, treat as a heuristic, not gospel.
    # Raised 0.5 -> 0.6 on 2026-09-03 by explicit decision, after the
    # stock-query fix pulled real ratios down to 0.09-0.46 and the one
    # video still above the old line sat at 0.55 with a VidPulse score of
    # 85.9. The 0.5 figure was never an official YouTube number - it is a
    # heuristic from 2026 creator-guide sources (docs/adr/0019) - but it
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

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+asyncpg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


settings = Settings()
