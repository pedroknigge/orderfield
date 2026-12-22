# Model catalog (intelligence × cost)

Advisory for the `/of` skill and the leader. Not a router. Not IQ ranks. Not a token budget.

> Hub: [AGENTS.md](../AGENTS.md) · Hints: [glossary.md#adapter_hints](glossary.md#adapter_hints) · Machine: [model-catalog.json](model-catalog.json)

Before **any model recommendation**, run `of models --adapter HARNESS --json`. Live output determines the currently advertised model IDs and alias resolutions. This static sheet is a **seed** for verified tiers/prices (`seed:<url>@<date>`); it does not discover new models. Live `of models --json` merges discovery with seed rows, **inferred** `tier_hint` when safe (no invented price), and an opt-in **fetched** cache (`--refresh-prices` via OpenRouter; prior cache on failure). Model choice still changes only after consent (`of patch --model-hints` / `of pack --model-tier` / `--model`). Do not silent-switch or invent `$/MTok`.

## Live discovery

```sh
of models --adapter codex --json
of models --adapter claude --json
of models --json                    # inventory all adapters
of models --adapter cursor --timeout 30 --json
```

Each invocation starts the installed CLI. Model listing does not send a user message, scrape home directories, cache results, change ORDER, or select a model. Harnesses may maintain their own catalog caches or built-in fallbacks; a fresh query is not proof of a fresh upstream fetch or guaranteed account entitlement. `checked_at` records query completion, not a release date. Provider order is preserved; lexical order and version-like names do not establish “latest” or “best”.

`--headroom` adds `headroom` and `roster` (opt-in: a usage probe may spend a harness turn, so plain `of models` never runs one). Before fanning out on a big task the leader runs `of models --headroom --json` (the user does not run the command). With no `--adapter` it is the full list. Each headroom row is `harness`, `used_percent` (smallest window only), `resets_at`, and `source` (`orca`, `native`, or `none`). `roster` orders harnesses with a number: lowest used percent, then earliest reset. A missing number or reset is `sin dato`. It does not change the exit code. Orca `account list --json` wins when its payload has `rateLimits`; otherwise Claude, Codex, Cursor, Grok, and agy (only agy ≥ 1.1.11) are probed one after another, each within its own `--timeout`. A Claude or print-mode probe may spend a turn. `of doctor` points at this list and does not probe.

JSON stdout is `{v: 1, kind: "model_discovery", adapters: [...]}`. Each adapter reports `adapter`, `source`, `checked_at`, `status`, `error`, and `models`. Each model exposes `model_id`, `resolved_model`, `display_name`, `description`, `is_default`, `recommendation`, `default_effort`, `efforts` (`effort`/`description`), `tier_hint`, `tier_source` (`seed` / `inferred` / `unknown`), `tier_note` (string or null), `price_public`, and `price_source` (`seed:…`, `fetched:…`, or `unknown`). Missing metadata is null or an empty effort list. Defaults and Codex upgrade recommendations come only from explicit provider fields. Claude's recommended default label stays in `display_name`; no guessed rank or default boolean. `agy models` tab-separated rows parse a trailing `low|medium|high|xhigh|max` model-id suffix into `efforts` and `default_effort`; ids without a suffix keep an empty effort list. Inferred tiers never invent `price_public`; fetched prices come only from the opt-in refresh cache.

| adapter | live source | limits |
|---|---|---|
| codex | app-server `initialize`, `initialized`, paginated `model/list` (`includeHidden: false`) | visible picker metadata; no thread or turn starts |
| claude | stream-json control `initialize` → `response.models` | no user messages; tools disabled, empty MCP and setting sources; version-dependent protocol |
| grok | `grok models` | advertised CLI list and explicit default |
| cursor | `agent models` (fallback binary `cursor-agent`) | account list; authentication failures explicit |
| agy | `agy models` | tab-separated IDs/display names; no default guessed |
| opencode / orca / qwen / generic | unsupported | no guessed list; OpenCode provider catalogs are not account entitlement |

Timeout defaults to 15 seconds **per adapter**, adjustable with `--timeout` (>0, at most 120). Reads and pagination share that deadline. Processes terminate after success and failure; POSIX cleanup also signals their group (hosts denying group signals fall back to the direct child). Output is bounded. Reports omit stderr, account banners, credentials, and raw provider errors. Status is `ok`, `missing`, `unsupported`, or `error`; safe error codes distinguish missing binaries, timeout, process I/O, malformed protocol, empty lists and command/provider failures. Inspect authentication with the harness itself; discovery does not start login.

Exit 0 means the selected query succeeded; exit 2 means it is missing/unsupported or failed. All-adapter inventory permits missing/unsupported rows, but exits 2 on any `error`; inspect every row. Invalid arguments exit nonzero. Harness startup can require writable runtime storage: in a sandbox with read-only Codex SQLite state, the caller can set `CODEX_SQLITE_HOME` to writable temporary storage without replacing `CODEX_HOME` or credentials.

Sources: [Codex app-server protocol](https://github.com/openai/codex/blob/main/codex-rs/app-server/README.md), [model/list documentation](https://developers.openai.com/codex/app-server/#list-models-modellist), and local `codex app-server --help`, `claude --help`, `grok models --help`, `agent models --help`, `agy models --help`. Proof: `tests/test_model_discovery.py` uses subprocesses through the public CLI. On discovery failure, do not fall back silently to the static table.

## Honesty

- **Smarter is not always costlier.** Claude Opus 5 lists cheaper than Claude Fable 5. Grok 4.6 lists cheaper than Opus 5. Composer 2.5 lists cheaper than many third-party frontier rows. A stronger model can also use fewer tokens — this sheet does not invent that number.
- **API list ≠ CLI bill.** Claude Code, Codex, and Cursor often bill a subscription or a usage pool. Rows below cite public sheets. Mark unknown when the harness has no public `$/unit`.
- **Tier hint is not an IQ rank.** `cheap|mid|frontier|unknown` is a propose hint for 0.7.47 `AdapterHints` (`cheap`/`frontier` only on argv). `mid` means name a model; do not invent a mid alias. Inferred family tokens: `sonnet`/`terra` mid; `neon`/`carbon`/`argon`/`orchestrator` frontier; `helium`/`hydrogen` cheap.
- **Do not promote `-fast`/`-ultrafast` variants.** They often consume about 2x tokens. Inference keeps inferred fast variants `cheap` (known cheap token) or `unknown` and sets `tier_note`; never infer mid/frontier from the base family. Explicit seed rows stay sourced catalog values.
- **Refresh from the cited URL.** `last_checked` is when a human (or this cut) read the sheet. If the sheet moved, mark unknown rather than keep a stale dollar.

## Sources (fetched 2026-09-07; 2026-12-22 live rows)

| id | sheet |
|---|---|
| `anthropic-api` | https://platform.claude.com/docs/en/about-claude/pricing |
| `openai-api` | https://developers.openai.com/api/docs/pricing |
| `xai-api` | https://docs.x.ai/developers/pricing |
| `cursor-models` | https://cursor.com/docs/models-and-pricing |
| `gemini-api` | https://ai.google.dev/gemini-api/docs/pricing (re-check; **not fetched** this cut) |
| `agy-models` | https://antigravity.google/docs/models/ (headless slugs: https://antigravity.google/docs/cli/headless/ ; CLI identifiers: https://antigravity.google/docs/enterprise/ ; fetched 2026-11-25) |
| `anthropic-releases` | https://github.com/anthropics/claude-code/releases/tag/v2.1.354 (Opus 5.6 / Sonnet 5.6 pricing; checked 2026-12-22) |
| `openrouter-models` | https://openrouter.ai/api/v1/models (public fetched cache; not an official provider sheet; checked 2026-12-22) |

agy Gemini 4 rows cite those Antigravity pages. They publish CLI identifiers and effort slugs, not $/MTok, so the price stays unknown. `agy models` also lists `gemini-helium-*` (cheap family token), `gemini-pro-orchestrator` / `gemini-pro-orchestrator-neon` (Orchestrator, frontier family token), and `claude-opus-5-5-*` / `claude-sonnet-5-5-*`; those suffix rows inherit or infer tier hints per family token and carry no invented $/MTok. See [adapters.md](../references/adapters.md#antigravity-agy) for the Orchestrator and `/swarm` preview boundary.

## Living table

| harness | model id | tier hint | public $/unit | notes | last_checked |
|---|---|---|---|---|---|
| claude | haiku | cheap | $1 / $5 per MTok in/out (Haiku 4.5 API) | AdapterHints cheap alias. Anthropic calls Haiku 4.5 near-frontier at this list price — do not treat cheap as weak. Claude Code may bill a subscription, not this API sheet. | 2026-09-07 |
| claude | sonnet | mid | $2 / $10 per MTok in/out (Sonnet 5 API) | No AdapterHints mid alias. Named `--model sonnet` or `claude-sonnet-5`. Standard $2/$10 (the planned Sep 2026 rise did not happen). Tokenizer on 4.7+ can emit more tokens for the same text. | 2026-09-07 |
| claude | opus | frontier | $5 / $25 per MTok in/out (Opus 5 API) | AdapterHints frontier alias. Opus 5 list is cheaper than Fable 5 ($10/$50) and retired Opus 4.1 ($15/$75). Smarter/newer is not always costlier. | 2026-09-07 |
| claude | claude-fable-5 | frontier | $10 / $50 per MTok in/out | Named model only. About 2x Opus 5 list. Cursor notes security-guardrail traffic can route to Opus. Do not invent an IQ rank. | 2026-09-07 |
| claude | claude-opus-5-6 | frontier | $4 / $20 per MTok in/out (Opus 5.6 API) | Live opus/default resolution on Claude Code 2.1.355 (2026-12-22). Claude v2.1.354 release notes: $4/$20, 1M context, default on most plans. Claude Code may bill a subscription, not this API sheet. Not an IQ rank. | 2026-12-22 |
| claude | claude-sonnet-5-6 | mid | $2 / $10 per MTok in/out (Sonnet 5.6 API) | Live sonnet resolution on Claude Code 2.1.355 (2026-12-22). Claude v2.1.354 release notes: $2/$10, 1M context. Named model only; no invented mid alias. | 2026-12-22 |
| claude | claude-haiku-5-5 | cheap | unknown | Live haiku resolution on Claude Code 2.1.355 (2026-12-22). Public $/MTok not re-verified in this cut; older haiku alias row cites the Haiku 4.5 sheet. | 2026-12-22 |
| claude | claude-fable-5-2 | frontier | unknown | Live fable resolution on Claude Code 2.1.355 (2026-12-22). Public $/MTok not re-verified in this cut; do not carry forward Fable 5 pricing silently. | 2026-12-22 |
| codex | gpt-5.6-luna | cheap | $0.20 / $1.20 per MTok in/out (short context) | No cheap alias. Named `--model` only. Long context doubles. Codex CLI may bill ChatGPT or API; this row is the OpenAI sheet. | 2026-09-07 |
| codex | gpt-5.3-codex | mid | $1.75 / $14 per MTok in/out | OpenAI specialized Codex row. Named `--model` only. Not an IQ rank. | 2026-09-07 |
| codex | gpt-5.6-terra | mid | $2 / $12 per MTok in/out (short context) | Named `--model` only. Long context doubles. Between Luna and Sol on the published sheet. | 2026-09-07 |
| codex | gpt-5.6-sol | frontier | $4 / $20 per MTok in/out (short context) | Named `--model` only. Promotional pricing through at least 2026-11-21. Cheaper list than `gpt-6-astra`. Long context doubles. | 2026-09-07 |
| codex | gpt-6-astra | frontier | $10 / $50 per MTok in/out (short context) | Named `--model` only. Higher list than Sol. Do not assume it uses fewer tokens. | 2026-09-07 |
| codex | gpt-6.3-astra | frontier | $8 / $40 per MTok in/out (OpenRouter fetched cache) | Live default on Codex CLI 0.179.0 (2026-12-22); rust-v0.179.0 default for eligible accounts. Price is the OpenRouter public cache, not re-checked on the official OpenAI sheet. Long context may cost more. Not an IQ rank. | 2026-12-22 |
| codex | gpt-6.2-astra | frontier | $8 / $40 per MTok in/out (OpenRouter fetched cache) | Live discovered on Codex CLI 0.179.0 (2026-12-22). Price is the OpenRouter public cache, not re-checked on the official OpenAI sheet. Not an IQ rank. | 2026-12-22 |
| codex | gpt-6.2-sol | frontier | $2 / $10 per MTok in/out (OpenRouter fetched cache) | Live discovered on Codex CLI 0.179.0 (2026-12-22). Name token sol is frontier; the provider description says Fast but the id is not a fast variant. OpenRouter cache price; official sheet not re-checked. | 2026-12-22 |
| codex | gpt-6.1-sol | frontier | $2 / $10 per MTok in/out (OpenRouter fetched cache) | Live discovered on Codex CLI 0.179.0 (2026-12-22). OpenRouter cache price; official OpenAI sheet not re-checked. | 2026-12-22 |
| codex | gpt-6.1-terra | mid | $1 / $5 per MTok in/out (OpenRouter fetched cache) | Live discovered on Codex CLI 0.179.0 (2026-12-22). Name token terra is mid. OpenRouter cache price; official OpenAI sheet not re-checked. | 2026-12-22 |
| codex | gpt-6-sol | frontier | $2 / $10 per MTok in/out (OpenRouter fetched cache) | Live discovered on Codex CLI 0.179.0 (2026-12-22). OpenRouter cache price; official OpenAI sheet not re-checked. | 2026-12-22 |
| codex | gpt-6-luna | cheap | $0.10 / $0.50 per MTok in/out (OpenRouter fetched cache) | Live discovered on Codex CLI 0.179.0 (2026-12-22). Name token luna is cheap. OpenRouter cache price; official OpenAI sheet not re-checked. | 2026-12-22 |
| cursor | composer-2.5 | cheap | $0.50 / $2.50 per MTok in/out | Cursor Models pool (included usage), not Other Models API credits. Named `--model` only. Often cheaper list than third-party frontier rows. | 2026-09-07 |
| cursor | grok-4.6 | mid | $2 / $6 per MTok in/out | Cursor Models pool. Fast variant is $4/$12 on the same sheet. Not a silent mix with the grok adapter. | 2026-09-07 |
| cursor | composer-2.5-fast | mid | $3 / $15 per MTok in/out | Same family as composer-2.5, higher list. Fast is not automatically smarter. | 2026-09-07 |
| cursor | auto | unknown | unknown | Cursor Auto Cost/Balance/Intelligence routes. Not a consented Orderfield model id. Do not treat Auto as a silent mix or a token budget. | 2026-09-07 |
| grok | grok-build-0.1 | cheap | $1 / $2 per MTok in/out (<200k prompt) | Named `--model` only; no cheap alias. ≥200k prompt doubles. Tool calls are extra on the xAI sheet. | 2026-09-07 |
| grok | grok-4.3 | mid | $1.25 / $2.50 per MTok in/out (<200k prompt) | Named `--model` only. 1M context. ≥200k prompt doubles. | 2026-09-07 |
| grok | grok-4.6 | frontier | $2 / $6 per MTok in/out (<200k prompt) | Named `--model` only. Cheaper list than Claude Opus 5. ≥200k prompt doubles. Do not invent a cheap/frontier alias. | 2026-09-07 |
| grok | grok-4.7 | frontier | $2 / $6 per MTok in/out (OpenRouter fetched cache) | Live default in the unified grok models list (2.0.21, 2026-12-22). OpenRouter cache price; xAI sheet not re-checked. Advisory tier hint, not an IQ rank. | 2026-12-22 |
| grok | gemini-helium | cheap | $1.50 / $7.50 per MTok in/out (OpenRouter fetched cache) | Cross-provider row in the unified grok models list (2.0.21, 2026-12-22). Family token helium is cheap; agy publishes separate `gemini-helium-*` effort slugs with no $/MTok. OpenRouter cache price, not Google's sheet. | 2026-12-22 |
| agy | gemini-4-neon | frontier | unknown | CLI identifier on the [enterprise table](https://antigravity.google/docs/enterprise/). Headless [`agy models`](https://antigravity.google/docs/cli/headless/) also lists `gemini-4-neon-xhigh`, `-high`, `-medium`, `-low`. Efforts low, medium (default), high, xhigh ([models](https://antigravity.google/docs/models/)). Named `--model` only; no frontier alias. Those pages do not publish $/MTok. Not an IQ rank. | 2026-11-25 |
| agy | gemini-4-carbon | frontier | unknown | CLI identifier `gemini-4-carbon`. Headless sample lists `gemini-4-carbon-high`, `-medium`, `-low`. Planner-class with Neon. That sample has no `-xhigh`. Named `--model` only. Public $/MTok unknown. | 2026-11-25 |
| agy | gemini-4-argon | frontier | unknown | CLI identifier `gemini-4-argon`. Headless sample lists `gemini-4-argon-high` and `-medium` only. Docs: removed 2026-11-30. Named `--model` only. Public $/MTok unknown. | 2026-11-25 |
| agy | gemini-4-hydrogen | cheap | unknown | CLI identifier `gemini-4-hydrogen`. Headless sample lists `gemini-4-hydrogen-xhigh`, `-high`, `-medium`, `-low`. Docs call it the fast executor and the default on Free, Plus, and standard Pro trials. The cheap hint is that split, not a price. No cheap alias. Public $/MTok unknown. | 2026-11-25 |
| orca | (user-config) | unknown | unknown | Spawn no-op: `task-create` has no `--model`. Hint may sit on disk. Do not invent a price or alias. | 2026-09-07 |
| qwen | (user-config) | unknown | unknown | Spawn no-op. Model stays in the user's Qwen config. Do not invent `-m` / `--model`. | 2026-09-07 |
| opencode | (user-config) | unknown | unknown | Named `--model` passes (0.9.16; propose `opencode-go/*` subscription ids, not the free `opencode/*` rows). Headless default is whatever the user's OpenCode config/service already has; children run `--standalone` with `OPENCODE_DISABLE_FREE_MODELS=1` default, so a free fallback dies loudly instead of silently training. Discovery via `opencode models` (no default marker; 90 ids live). No invented alias or price. | 2026-11-29 |
| generic | (user-config) | unknown | unknown | `OF_AGENT` argv passthrough. No kernel model catalog and no fake token budget. | 2026-09-07 |

## How the leader uses this

1. Run `of models --adapter HARNESS --json` before any model recommendation; require `status=ok`. Query each proposed harness for a mix.
2. Read this page (or `docs/model-catalog.json`) for supplemental **tier hint + list price + notes + last_checked**. Re-check stale price sources before quoting them. New models and resolutions have unknown prices until verified. Explain task tradeoffs without inventing performance ranks or assuming newer means better.
3. Ask same-harness vs multi-harness mix. On mix, `of detect` (present / missing / PATH≠auth). Do not pick a model just because another harness lists a cheaper sheet.
4. On yes: `of patch --model-hints` / `of pack --model-tier` / `--model NAME`. Never silent switch.

`of doctor` prints one `catalog` pointer. The kernel does not score this table, does not enforce a token ceiling, and does not route spawn from it.

## What this is not

Not a process supervisor. Not a bot org. Not a fake token budget. Not `of merge`. Not `of catalog`. Not a silent router.

Class: `ModelCatalog` in `scripts/of/model_catalog.py`. Proof: `ModelCatalogHonesty` / `SkillModelCatalogConsult`.
