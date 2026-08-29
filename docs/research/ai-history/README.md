# AI Research-History Import

These prompts turn prior AI-assisted procurement work into reviewable inputs for Benchmark and Maestro planning. Raw conversation exports and initial derived results may contain workplace-sensitive information and must remain under the gitignored `data/private/` tree.

## Files to create

### Gemini

Paste [01-gemini-recall-export.md](./prompts/01-gemini-recall-export.md) into Gemini. Save each returned JSONL part as:

```text
data/private/ai_research_history/raw/gemini/gemini-memory-export.part-001.jsonl
data/private/ai_research_history/raw/gemini/gemini-memory-export.part-002.jsonl
...
```

If Gemini reports that it cannot access some conversations, keep that limitation in the export. Do not manually fill gaps from memory.

### Antigravity

Place any provider exports (`.json`, `.jsonl`, `.md`, `.html`, or `.zip`) under:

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
```

## What to send back for review

After checking for sensitive information, attach these six files from `derived/`. The raw exports normally should not be posted into chat. Approved, sanitized conclusions can later be promoted into tracked architecture/domain documentation; nothing in `data/private/` is authoritative by itself.
