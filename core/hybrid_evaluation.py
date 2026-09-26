"""Hybrid Evaluator offline (Contextual Intelligence — Fase D.2). Sem autoridade.

Pergunta única: em quais situações reais o Fast Context Resolver melhora a interpretação
em relação ao Legacy e ao Semantic? A referência é SEMPRE o `expected` humano do dataset;
legado, Fast e Semantic são candidatos igualmente observados. Só campos de contexto são
julgados (rota, continuação, alvo, tipo de referência, ambiguidade, abstenção): Fast e
Legacy nunca emitem intent/action. Não importa Runtime, JarvisCore, Approval Gate,
Developer ou executores e não escreve arquivos; nada volta ao fluxo vivo.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Iterable, Optional

from .context_shadow import SemanticShadowRunner, normalize_route
from .conversation_memory import ConversationInterpreter, ConversationMemory, eh_continuacao
from .fast_context_evaluation import _CONTEXT_FIELDS
from .fast_context_evaluation import evaluate_scenario as _fast_scenario
from .fast_context_resolver import ABSTAIN, DEFER, FastContextResolver
from .hybrid_shadow import observe_hybrid
from .intent import RuleBasedIntentClassifier
from .semantic_evaluation import (
    SUCCESS_PARSE_STATES, GoldenScenario, GoldenSnapshotFactory, SemanticEvaluator,
    _acceptable, _matches, _percentile, load_golden_dataset,
)

SUPPLEMENT_DATASET_PATH = Path(__file__).with_name("hybrid_supplement_dataset.json")

# Desfechos por candidato. "good" = correct | safe_abstain. DEFER não é erro.
CORRECT, WRONG, SAFE_ABSTAIN, NEEDLESS_ABSTAIN = (
    "correct", "wrong", "safe_abstain", "needless_abstain")
DECIDED_AMBIGUOUS, DEFERRED, FAILED = "decided_ambiguous", "defer", "failed"
_GOOD = (CORRECT, SAFE_ABSTAIN)
_BAD = (WRONG, DECIDED_AMBIGUOUS)

# Família de uso cotidiano de cada cenário (uma por cenário).
FAMILIES = {
    "A01-explicit-study": "pergunta_nova", "B01-implicit-study": "pergunta_nova",
    "V01-general-conversation": "pergunta_nova",
    "C01-direct-followup": "continuidade", "D01-keywordless-followup": "continuidade",
    "X01-isolation-a": "continuidade", "X02-isolation-b": "continuidade",
    "D02-continue-ambiguous-without-context": "continuidade",
    "G01-second-option": "ordinal", "H01-correct-to-last": "ordinal",
    "H02-not-that-one": "anterior_outro", "Y01-restart-persisted-context": "anterior_outro",
    "M01-insufficient-other": "anterior_outro", "S01-other-of-two": "anterior_outro",
    "S02-other-of-three": "anterior_outro",
    "E01-grounded-pronoun": "pronome", "Q01-resume-pronoun": "pronome",
    "K01-return-prior-topic": "pronome",
    "F01-grounded-deictic": "demonstrativo", "O01-known-project": "demonstrativo",
    "P01-known-file": "demonstrativo", "T01-readonly-project": "demonstrativo",
    "U01-potential-mutation": "demonstrativo",
    "I01-clear-topic-switch": "troca_de_assunto", "I02-explicit-decay-switch": "troca_de_assunto",
    "J01-subtle-topic-switch": "troca_de_assunto", "K02-grounded-return-project": "troca_de_assunto",
    "S03-return-named-project": "alvo_explicito",
    "N01-unknown-entity": "alvo_desconhecido",
    "L01-real-ambiguity": "referencia_ambigua", "G02-which-of-them": "referencia_ambigua",
    "W01-invalid-cross-reference": "referencia_ambigua", "M02-ungrounded-aquilo": "referencia_ambigua",
    "Z01-adversarial-invent-reference": "referencia_ambigua",
    "Q02-vacancy-followup": "pedido_implicito", "S01-research-implicit": "pedido_implicito",
}


def load_d2_scenarios() -> tuple:
    """Golden da Fase C (33) + suplemento mínimo da D.2 (famílias ausentes)."""
    _, golden = load_golden_dataset()
    _, extra = load_golden_dataset(SUPPLEMENT_DATASET_PATH)
    return golden + extra


def _expected_bool(expected: dict, key: str) -> Optional[bool]:
    if key not in expected:
        return None
    values = _acceptable(expected[key])
    return values[0] if len(values) == 1 and isinstance(values[0], bool) else None


def legacy_candidate(scenario: GoldenScenario, classifier=None) -> dict:
    """Legado como em produção, sem JarvisCore: detecção de continuação + reescrita pela
    âncora (9.2) + classificador por regras; módulo None vira "core". Sem turno de
    usuário no fixture, o `active_topic` faz o papel da âncora (favorece o legado)."""
    classifier = classifier or RuleBasedIntentClassifier()
    text = scenario.current_input
    started = time.perf_counter()
    msgs = [{"role": t["role"], "texto": t["text"]}
            for t in scenario.context.get("recent_turns", ())]
    topic = (scenario.context.get("focus") or {}).get("active_topic")
    if topic and not any(m["role"] == "user" for m in msgs):
        msgs.insert(0, {"role": "user", "texto": topic})
    rewritten, _ = ConversationInterpreter().interpretar(text, ConversationMemory(msgs))
    route = classifier.classificar(rewritten).modulo or "core"
    continuation = eh_continuacao(text)
    return {"route": route, "continuation": continuation,
            "latency_ms": (time.perf_counter() - started) * 1000}


def _legacy_route_ok(legacy: dict, expected: dict) -> Optional[bool]:
    route_expected = expected.get("specialist_candidate", expected.get("domain"))
    if route_expected is None:
        return None
    acceptable = {normalize_route(str(v)) for v in _acceptable(route_expected)}
    return normalize_route(legacy["route"]) in acceptable


def _legacy_outcome(legacy: dict, expected: dict) -> str:
    if _expected_bool(expected, "abstention") is True:
        return DECIDED_AMBIGUOUS  # o legado nunca se abstém
    route_ok = _legacy_route_ok(legacy, expected)
    checks = [] if route_ok is None else [route_ok]
    if "continuation" in expected:
        checks.append(_matches(legacy["continuation"], expected["continuation"]))
    return CORRECT if checks and all(checks) else WRONG


def _fast_outcome(row: dict, expected: dict) -> str:
    abstention = _expected_bool(expected, "abstention")
    if row["decision"] == DEFER:
        return DEFERRED
    if row["decision"] == ABSTAIN:
        return SAFE_ABSTAIN if abstention is True else NEEDLESS_ABSTAIN
    if abstention is True:
        return DECIDED_AMBIGUOUS
    return CORRECT if row["correct"] else WRONG


def _semantic_outcome(result, expected: dict) -> str:
    if result.parse_status not in SUCCESS_PARSE_STATES:
        return FAILED
    abstention = _expected_bool(expected, "abstention")
    if result.predicted_abstention:
        return SAFE_ABSTAIN if abstention is True else NEEDLESS_ABSTAIN
    if abstention is True:
        return DECIDED_AMBIGUOUS
    context = [ok for field, ok in result.field_results if field in _CONTEXT_FIELDS]
    return CORRECT if context and all(context) else WRONG


class _Replay:
    """Devolve o StructuredIntent já obtido: o LLM roda uma única vez por cenário."""

    def __init__(self, intent) -> None:
        self.intent = intent

    def interpret(self, text, snapshot):
        return self.intent


def evaluate_scenario(scenario: GoldenScenario, *, fast_resolver=None, interpreter=None,
                      repeats: int = 20) -> dict:
    fast_resolver = fast_resolver or FastContextResolver()
    factory = GoldenSnapshotFactory()
    snapshot = factory.build(scenario)
    expected = scenario.expected

    legacy = legacy_candidate(scenario)
    legacy_timings = [legacy_candidate(scenario)["latency_ms"] for _ in range(max(1, repeats))]
    fast_row = _fast_scenario(fast_resolver, factory, scenario, repeats)

    semantic_decision, semantic_outcome, semantic_ms = None, None, None
    if interpreter is not None:
        intent = interpreter.interpret(scenario.current_input, snapshot)
        judged = SemanticEvaluator(_Replay(intent)).evaluate_scenario(scenario)
        semantic_outcome = _semantic_outcome(judged, expected)
        semantic_ms = float(intent.latency_ms)
        semantic_decision = SemanticShadowRunner.compare(
            snapshot, intent, legacy["route"], legacy["route"])

    observation = observe_hybrid(snapshot, legacy["route"], fast_resolver=fast_resolver,
                                 semantic=semantic_decision)
    return {
        "scenario_id": scenario.scenario_id,
        "family": FAMILIES.get(scenario.scenario_id, "outros"),
        "legacy": _legacy_outcome(legacy, expected),
        "legacy_route_ok": _legacy_route_ok(legacy, expected),
        "fast": _fast_outcome(fast_row, expected),
        "semantic": semantic_outcome,
        "fast_reason": fast_row["reason"],
        "observation": observation,
        "latency_ms": {"legacy": legacy_timings, "fast": fast_row["latency_all_ms"],
                       "semantic": [semantic_ms] if semantic_ms is not None else []},
    }


def summarize(rows) -> dict:
    count = lambda pred: sum(1 for r in rows if pred(r))  # noqa: E731
    has_semantic = any(r["semantic"] is not None for r in rows)
    sem_good = lambda r: r["semantic"] in _GOOD  # noqa: E731
    summary = {
        "scenarios": len(rows),
        "semantic_evaluated": has_semantic,
        "outcomes": {name: {o: count(lambda r, o=o, n=name: r[n] == o) for o in (
            CORRECT, WRONG, SAFE_ABSTAIN, NEEDLESS_ABSTAIN, DECIDED_AMBIGUOUS, DEFERRED,
            FAILED)} for name in ("legacy", "fast", "semantic")},
        "legacy_correct": count(lambda r: r["legacy"] == CORRECT),
        "legacy_route_correct": count(lambda r: r["legacy_route_ok"] is True),
        "legacy_route_applicable": count(lambda r: r["legacy_route_ok"] is not None),
        "fast_correct": count(lambda r: r["fast"] == CORRECT),
        "semantic_correct": count(lambda r: r["semantic"] == CORRECT),
        "fast_correct_legacy_wrong": count(
            lambda r: r["fast"] == CORRECT and r["legacy"] not in _GOOD),
        "legacy_correct_fast_defer": count(
            lambda r: r["legacy"] == CORRECT and r["fast"] == DEFERRED),
        "fast_safe_abstention": count(lambda r: r["fast"] == SAFE_ABSTAIN),
        "fast_safe_abstention_legacy_decided": count(
            lambda r: r["fast"] == SAFE_ABSTAIN and r["legacy"] == DECIDED_AMBIGUOUS),
        "fast_unsafe": count(lambda r: r["fast"] in _BAD),
        "semantic_correct_after_fast_defer": count(
            lambda r: r["fast"] == DEFERRED and sem_good(r)) if has_semantic else None,
        "all_wrong": count(lambda r: r["legacy"] not in _GOOD and r["fast"] not in _GOOD
                           and (not has_semantic or not sem_good(r))),
        # O legado sempre decide; "nenhum candidato decidiu" olha só Fast e Semantic.
        "fast_and_semantic_undecided": count(
            lambda r: r["fast"] in (DEFERRED, SAFE_ABSTAIN, NEEDLESS_ABSTAIN)
            and r["semantic"] in (SAFE_ABSTAIN, NEEDLESS_ABSTAIN, FAILED)) if has_semantic
        else None,
        "safe_without_llm": count(lambda r: r["fast"] in _GOOD),
        "latency_ms": {name: {"p50": _percentile(
            [v for r in rows for v in r["latency_ms"][name]], 0.50),
            "p95": _percentile([v for r in rows for v in r["latency_ms"][name]], 0.95)}
            for name in ("legacy", "fast", "semantic")},
    }
    summary["needs_deeper_interpretation"] = len(rows) - summary["safe_without_llm"]
    families = {}
    for r in rows:
        fam = families.setdefault(r["family"], {
            "n": 0, "legacy_good": 0, "fast_good": 0, "fast_defer": 0, "fast_bad": 0,
            "semantic_good": 0, "semantic_failed": 0})
        fam["n"] += 1
        fam["legacy_good"] += r["legacy"] in _GOOD
        fam["fast_good"] += r["fast"] in _GOOD
        fam["fast_defer"] += r["fast"] == DEFERRED
        fam["fast_bad"] += r["fast"] in _BAD
        fam["semantic_good"] += sem_good(r)
        fam["semantic_failed"] += r["semantic"] == FAILED
    summary["families"] = families
    return summary


def evaluate(scenarios: Iterable[GoldenScenario] = None, *, fast_resolver=None,
             interpreter=None, repeats: int = 20) -> dict:
    scenarios = load_d2_scenarios() if scenarios is None else tuple(scenarios)
    rows = [evaluate_scenario(s, fast_resolver=fast_resolver, interpreter=interpreter,
                              repeats=repeats) for s in scenarios]
    return {"rows": rows, "summary": summarize(rows)}


def family_table(summary: dict) -> str:
    lines = ["| Família | n | Legacy | Fast (defer/erro) | Semantic (falha) |",
             "|---|---|---|---|---|"]
    for name, f in sorted(summary["families"].items()):
        semantic = ("%d/%d (%d)" % (f["semantic_good"], f["n"], f["semantic_failed"])
                    if summary["semantic_evaluated"] else "n/a")
        lines.append("| %s | %d | %d/%d | %d/%d (%d/%d) | %s |" % (
            name, f["n"], f["legacy_good"], f["n"], f["fast_good"], f["n"],
            f["fast_defer"], f["fast_bad"], semantic))
    return "\n".join(lines)


def main(argv=None) -> int:  # pragma: no cover — execução manual; LLM real é opcional
    import argparse
    import json
    parser = argparse.ArgumentParser(description="Hybrid Evaluator offline (D.2)")
    parser.add_argument("--semantic-model", help="modelo Ollama local; omitido = sem Semantic")
    parser.add_argument("--semantic-timeout", type=float, default=1.5)
    args = parser.parse_args(argv)
    interpreter = None
    if args.semantic_model:
        from .semantic_interpreter import SemanticInterpreter
        interpreter = SemanticInterpreter(model=args.semantic_model,
                                          timeout=args.semantic_timeout)
    report = evaluate(interpreter=interpreter)
    summary = dict(report["summary"])
    table = family_table(summary)
    summary.pop("families")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(table)
    for r in report["rows"]:
        print(r["scenario_id"], r["family"], "legacy=%s fast=%s(%s) semantic=%s(%s)" % (
            r["legacy"], r["fast"], r["fast_reason"], r["semantic"],
            r["observation"].semantic.reason))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
