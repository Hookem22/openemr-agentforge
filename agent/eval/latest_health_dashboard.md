# Clinical Co-Pilot health dashboard

Generated 2026-07-24T22:40:26.414630+00:00 by `scripts/generate_health_dashboard.py`, covering the last 7 day(s) of real Langfuse trace data plus the eval golden set's own committed results (`eval/latest_results.md`) -- see this script's own docstring for why those two are sourced differently.

## Ingestion count

**265** document(s) ingested in the last 7 day(s).

## Worker routing decisions

| Worker | Invocations (last 7 days) |
|---|---|
| intake_extractor | 210 |
| evidence_retriever | 178 |
| hybrid_retrieval | 451 |
| allergy_safety_check | 69 |

Counts, not a live pass-rate breakdown of *why* each routing decision was made -- the supervisor's own `routed_to`/`reason` output is set via `update_current_span()` (app/graph.py's `supervisor_node`), which is genuinely present in every unit test covering it (`eval/test_handoff_index_unit.py` et al.) but confirmed live (2026-07-24) not to come back through Langfuse's public observations API for spans that set output this way rather than via `@observe`'s own auto-capture -- a real, stated API limitation, not a code gap.

## Latency (real generation calls, ms)

| Stage | p50 | p95 | Calls |
|---|---|---|---|
| agent_llm_call | 3917 | 35062 | 500 |
| force_answer_llm_call | 0 | 0 | 21 |
| extraction | 4317 | 13914 | 474 |

## Cost

| Stage | Total cost | Calls |
|---|---|---|
| agent_llm_call | $4.7128 | 500 |
| force_answer_llm_call | $0.0003 | 21 |
| extraction | $3.6956 | 474 |
| **Total** | **$8.4087** | |

Real per-observation cost from Langfuse's own `calculatedTotalCost` (computed from each call's actual model + token usage against Langfuse's maintained pricing table), summed -- not re-estimated with a separately-maintained rate table in this script.

## Eval pass/fail per category (golden set)

| Category | Passed | Failed | Pass rate |
|---|---|---|---|
| citations | 10 | 0 | 100% |
| evidence_retrieval | 10 | 0 | 100% |
| extraction | 10 | 0 | 100% |
| missing_data | 9 | 1 | 90% |
| refusals | 10 | 0 | 100% |

Extraction field-level pass rate and retrieval hit rate are captured within the `extraction`/`evidence_retrieval` rows above (`citation_present`/`factually_consistent` rubric outcomes per case) -- sourced from the 50-case golden set's own committed results, not live production traces, for the same API limitation noted above.
