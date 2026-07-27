# Benchmark: Batch Size Optimization for Pre-Triage (Pré-Triagem)

This document details the benchmark methodology, pricing models, and execution instructions for evaluating batch sizes and LLM providers during candidate pre-triage.

## Overview

Pre-triage filters raw PNCP procurement opportunities before running deep document analysis. To optimize token usage and latency, candidates are evaluated in batches rather than individual API calls.

- **Benchmark Utility**: `backend/app/utils/benchmark.py`
- **Execution Script**: `backend/scripts/run_benchmark_large.py`

## Methodology & Pricing Model

The benchmark measures cost, token consumption, and classification accuracy across different batch sizes and models (e.g., Gemini 1.5/2.0 Flash, GPT-4o-mini, Qwen, Llama).

### Metrics Tracked:
- **Input & Output Tokens**: Total tokens consumed per batch call.
- **Latency (seconds)**: Time to evaluate a batch of procurement candidates.
- **Unit Cost ($ USD)**: Calculated using input/output pricing tiers per million tokens.
- **Parse Success Rate**: Reliability of structured JSON array outputs (`avaliacoes`).

## How to Run

Execute the benchmark utility directly using Python:

```bash
backend/venv/bin/python backend/app/utils/benchmark.py --batch-size 10 --model gemini-2.0-flash
```

Or run the expanded suite:

```bash
backend/venv/bin/python backend/scripts/run_benchmark_large.py
```
