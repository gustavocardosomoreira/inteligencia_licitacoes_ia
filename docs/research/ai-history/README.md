# AI Research-History Import

These prompts turn prior AI-assisted procurement work into reviewable inputs for Benchmark and Maestro planning. Raw conversation exports and initial derived results may contain workplace-sensitive information and must remain under the gitignored `data/private/` tree. See [gemini-memory-takeout-capabilities.md](./gemini-memory-takeout-capabilities.md) for the verified product limits.

## Files to create

### Gemini

Use a fresh standard Gemini Web text chat, not a Gem or Live chat. Verify that the intended personal account has Keep Activity and *Settings & help → Personal Intelligence → Memory* enabled. Then paste [01-gemini-recall-export.md](./prompts/01-gemini-recall-export.md).

If Gemini returns `MEMORY_UNAVAILABLE`, stop. A prompt cannot grant inaccessible history; proceed directly to Takeout. If it succeeds, save each optional memory-derived JSONL part as:

```text
data/private/ai_research_history/raw/gemini-memory-leads/gemini-memory-leads.part-001.jsonl
data/private/ai_research_history/raw/gemini-memory-leads/gemini-memory-leads.part-002.jsonl
...
```

This is a supplemental lead set, not a transcript export. If Gemini reports unavailable periods or topics, preserve the limitation and do not manually fill gaps.

### Antigravity

In Google Takeout select both:

- **Gemini** for saved Gem definitions/data;
- **My Activity → All activity data included → Gemini Apps** for retained chats, generated media, and uploads.

Place all delivered parts without renaming their internal contents under:

```text
data/private/ai_research_history/raw/provider-exports/
```

Then paste [02-antigravity-folder-synthesis.md](./prompts/02-antigravity-folder-synthesis.md) into Antigravity while it is opened on this repository. It must write:

```text
data/private/ai_research_history/derived/case-index.jsonl
data/private/ai_research_history/derived/benchmark-planning-patterns.md
data/private/ai_research_history/derived/organizational-memory-candidates.jsonl
data/private/ai_research_history/derived/evaluation-scenarios.jsonl
data/private/ai_research_history/derived/conflicts-and-open-questions.md
data/private/ai_research_history/derived/source-coverage.md
data/private/ai_research_history/derived/takeout-schema-map.md
data/private/ai_research_history/derived/gems-catalog.jsonl
```

## What to send back for review

After checking for sensitive information, attach these eight files from `derived/`. The raw exports normally should not be posted into chat. Approved, sanitized conclusions can later be promoted into tracked architecture/domain documentation; nothing in `data/private/` is authoritative by itself.
