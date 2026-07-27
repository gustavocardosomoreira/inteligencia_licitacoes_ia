# Benchmark: HelBERT Engine vs. Ground Truth

This document outlines the evaluation suite comparing `HelBERTEngine` against ground truth procurement datasets.

## Overview

`HelBERTEngine` uses domain-adapted semantic embeddings to pre-filter PNCP procurement opportunities based on title and description relevance before passing candidate items to LLM agents.

- **Engine Module**: `backend/app/services/helbert_engine.py`
- **Test Suite**: `backend/tests/test_filtering_efficacy.py`
- **Evaluation Dataset**: `data/pncp_samples/ground_truth_large.json` (or `ground_truth.json`)

## Threshold Sweeps & Performance Targets

The benchmark runs threshold sweeps to establish target precision and recall constraints:

| Threshold | Target Metric Target | Purpose |
| :--- | :--- | :--- |
| `0.10` | **Recall $\ge 98.0\%$**, **Precision $\ge 75.0\%$** | Ultra-broad retrieval; ensures zero false negatives |
| `0.35` | **Precision $\ge 85.0\%$** | High-precision candidate narrowing |

## How to Run Verification Tests

Run the PyTest suite targeting semantic filtering efficacy:

```bash
backend/venv/bin/python -m pytest backend/tests/test_filtering_efficacy.py -v
```
