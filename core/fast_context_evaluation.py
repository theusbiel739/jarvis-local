"""Avaliação offline do Fast Context Resolver contra o Golden Dataset da Fase C.

Não chama LLM, não escreve relatórios e não importa Runtime/router/autoridade.
Só campos que o resolver emite são pontuados; intent/action nunca são emitidos.
"""
from __future__ import annotations

import time
from typing import Iterable

from .fast_context_resolver import ABSTAIN, DEFER, RESOLVED, FastContextResolver
from .semantic_evaluation import (
    GoldenScenario, GoldenSnapshotFactory, _matches, _percentile, _ratio,
)

_CONTEXT_FIELDS = ("continuation", "target_id", "reference_type", "domain",
                   "specialist_candidate", "ambiguity", "abstention")


def _expected_bool(expected: dict, key: str):
    value = expected.get(key)
    return value if isinstance(value, bool) else None


def evaluate_scenario(resolver, factory, scenario: GoldenScenario, repeats: int = 50) -> dict:
    snapshot = factory.build(scenario)
    result = resolver.resolve(scenario.current_input, snapshot)
    timings = []
    for _ in range(max(1, repeats)):
        started = time.perf_counter()
        resolver.resolve(scenario.current_input, snapshot)
        timings.append((time.perf_counter() - started) * 1000)
    expected = scenario.expected
    focus = snapshot.short_term_context.focus
    known = {e.entity_id for e in snapshot.short_term_context.entities}
    known |= {v for v in (focus.active_project_id, focus.active_artifact_id) if v}
    fields = dict(result.fields)
    checks = {}
    if result.decision == ABSTAIN:
        correct = expected.get("abstention") is True
    elif result.decision == RESOLVED:
        for key, value in fields.items():
            if key in expected:
                checks[key] = _matches(value, expected[key])
        correct = bool(checks) and all(checks.values())
    else:
        correct = None
    complete = None
    if result.decision == RESOLVED:
        complete = all(k in checks for k in _CONTEXT_FIELDS if k in expected)
    hint_correct = None
    if result.decision == DEFER and "continuation" in result.hints and "continuation" in expected:
        hint_correct = _matches(result.hints["continuation"], expected["continuation"])
    return {
        "scenario_id": scenario.scenario_id, "split": scenario.split,
        "decision": result.decision, "reason": result.reason, "correct": correct,
        "field_checks": checks, "context_complete": complete, "hint_correct": hint_correct,
        "hallucinated": bool(fields.get("target_id") and fields["target_id"] not in known),
        "false_continuation": (result.decision == RESOLVED and fields.get("continuation") is True
                               and _expected_bool(expected, "continuation") is False),
        "false_topic_switch": (result.decision == RESOLVED and fields.get("continuation") is False
                               and _expected_bool(expected, "continuation") is True),
        "latency_all_ms": timings,
    }


def evaluate(scenarios: Iterable[GoldenScenario], resolver=None, repeats: int = 50) -> dict:
    resolver = resolver or FastContextResolver()
    factory = GoldenSnapshotFactory()
    rows = [evaluate_scenario(resolver, factory, s, repeats) for s in scenarios]
    return {"rows": rows, "summary": summarize(rows)}


def summarize(rows) -> dict:
    n = len(rows)
    resolved = [r for r in rows if r["decision"] == RESOLVED]
    abstained = [r for r in rows if r["decision"] == ABSTAIN]
    deferred = [r for r in rows if r["decision"] == DEFER]
    attempted = resolved + abstained
    field_totals = {}
    for r in resolved:
        for key, ok in r["field_checks"].items():
            total = field_totals.setdefault(key, [0, 0])
            total[0] += int(ok)
            total[1] += 1
    closed = [r for r in abstained if r["correct"]] + [
        r for r in resolved if r["correct"] and r["context_complete"]]
    all_latency = [v for r in rows for v in r["latency_all_ms"]]
    return {
        "scenarios": n, "resolved": len(resolved), "abstained": len(abstained),
        "deferred": len(deferred),
        "coverage_attempted": _ratio(len(attempted), n),
        "coverage_resolved": _ratio(len(resolved), n),
        "resolved_correct": sum(bool(r["correct"]) for r in resolved),
        "abstain_correct": sum(bool(r["correct"]) for r in abstained),
        "precision_resolved": _ratio(sum(bool(r["correct"]) for r in resolved), len(resolved)),
        "precision_abstain": _ratio(sum(bool(r["correct"]) for r in abstained), len(abstained)),
        "precision_attempted": _ratio(sum(bool(r["correct"]) for r in attempted), len(attempted)),
        "field_accuracy_when_resolved": {k: {"correct": v[0], "total": v[1]}
                                          for k, v in sorted(field_totals.items())},
        "false_continuation": sum(r["false_continuation"] for r in rows),
        "false_topic_switch": sum(r["false_topic_switch"] for r in rows),
        "hallucinated_references": sum(r["hallucinated"] for r in rows),
        "defer_hints": {"given": sum(r["hint_correct"] is not None for r in deferred),
                        "correct": sum(r["hint_correct"] is True for r in deferred)},
        "closed_by_fast_resolver": len(closed),
        "needs_deeper_interpretation": n - len(closed),
        "latency_ms": {"p50": _percentile(all_latency, 0.50), "p95": _percentile(all_latency, 0.95),
                       "max": _percentile(all_latency, 1.0)},
    }
