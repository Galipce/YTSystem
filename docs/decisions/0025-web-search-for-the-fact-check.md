# ADR 0025 — Web search inside the Claude Code CLI for the fact check

- Status: Accepted
- Date: 2026-12-31

## Context
ADR 0023 runs production text through the Claude Code CLI with every tool switched off. The fact
check (spec 0030) must compare a script's figures with sources newer than the model's knowledge: the
two Delta Ledger videos of 2026-12-28 reached approval with wrong figures. The project buys nothing new.
A probe on the home server (2026-12-31, one counted request, 18 s) showed that the CLI's own WebSearch
works in print mode together with a JSON schema, and that its results list the found addresses.

## Decision
This amends ADR 0023: one request kind, asked for explicitly (`web_search`), runs with exactly one
tool, WebSearch. Every other request keeps no tool at all. Page fetching, files and shell stay off.
The addresses a verdict may name are read by code from the search results, not from the model's answer.
No other text provider may serve such a request; it is refused, never answered without a search.

## Consequences
- No new service, key or bill; at most 3 more counted requests per script.
- Text from the web reaches the model. The answer stays data: a verdict without a returned address does
  not count, and a correction may only replace a sentence that a finding names, without a new figure.
- The model judges from search results, not whole pages; a claim it cannot settle is "not found" and is
  shown to the owner.
- The code depends on the wording of the CLI's search results. If it changes, no address is found, the
  check does not finish, nothing is recorded and the 24-hour message goes out.

## Alternatives considered
- **A search API (Brave, Tavily, Google):** a new account and key, and a bill beyond the free quota.
- **WebFetch as well:** whole pages settle more claims, but bring far more foreign text and time.
- **The model's memory:** cannot know newer sources, the very failure this is for.

## Revisit triggers
- More than a third of the claims are "not found" over ten videos.
- The daily request allowance runs out because of the checks.
