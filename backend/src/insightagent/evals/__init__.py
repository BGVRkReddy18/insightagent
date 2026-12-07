"""Evaluation harness: run the agent (and a no-tools baseline) on synthetic datasets with planted
problems, and score the reports by code against exact answer keys.

    python -m insightagent.evals guardrails             # no AI calls
    python -m insightagent.evals run --system agent     # uses AI quota (cached, resumable)
    python -m insightagent.evals summary                # writes eval/results/summary.json
"""
