"""Evaluator offline da Contextual Intelligence v1 — Fase C.

O módulo consome ground truth humano e StructuredIntent. Não importa Runtime,
JarvisCore, especialistas, Approval Gate, Developer ou executores, e não escreve
relatórios automaticamente. O classificador legado é uma entrada observacional.
"""
from __future__ import annotations

import json
import math
import statistics
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, Iterable, Optional, Tuple

from .context_contract import (
    ContextEntity, ContextFocus, ContextLongTermMemory, ContextOperationalState,
    ContextShortTerm, ContextSnapshot, ContextSourceRef, ContextTurn,
)
from .context_shadow import normalize_route
from .semantic_contract import StructuredIntent


DATASET_SCHEMA_VERSION = "1.0"
DEFAULT_DATASET_PATH = Path(__file__).with_name("semantic_golden_dataset.json")
SUCCESS_PARSE_STATES = frozenset(("understood", "ambiguous", "insufficient"))
ABSTENTION_STATES = frozenset(("ambiguous", "insufficient"))
CONFIDENT_WRONG_THRESHOLD = 0.8
CALIBRATION_BINS = ((0.0, 0.2), (0.2, 0.4), (0.4, 0.6), (0.6, 0.8), (0.8, 1.0))
EVALUATED_FIELDS = (
    "intent", "domain", "action", "continuation", "reference_type", "target_id",
    "specialist_candidate", "ambiguity", "abstention",
)


@dataclass(frozen=True)
class GoldenScenario:
    scenario_id: str
    split: str
    categories: Tuple[str, ...]
    conversation_id: str
    sequence_id: Optional[str]
    turn_index: int
    current_input: str
    context: dict
    expected: dict


@dataclass(frozen=True)
class EvaluationTiming:
    context_builder_ms: float
    queue_delay_ms: float
    semantic_interpreter_ms: float
    parse_ms: float
    evaluator_ms: float
    total_shadow_ms: float


@dataclass(frozen=True)
class ScenarioEvaluation:
    scenario_id: str
    split: str
    categories: Tuple[str, ...]
    field_results: Tuple[Tuple[str, bool], ...]
    applicable_fields: int
    correct_fields: int
    scenario_correct: bool
    parse_success: bool
    predicted_abstention: bool
    expected_abstention: Optional[bool]
    expected_continuation: Optional[bool]
    topic_continuation_expected: bool
    hallucinated_reference: bool
    false_continuation: bool
    false_topic_switch: bool
    confident_wrong: bool
    confidence: float
    legacy_candidate: Optional[str]
    legacy_semantic_agreement: Optional[bool]
    legacy_correct: Optional[bool]
    semantic_candidate_correct: Optional[bool]
    comparison_outcome: Optional[str]
    timing: EvaluationTiming
    parse_status: str
    fallback_reason: Optional[str]


@dataclass(frozen=True)
class EvaluationReport:
    dataset_schema_version: str
    dataset_name: str
    split: str
    scenario_count: int
    categories: Tuple[str, ...]
    metrics: dict
    calibration_bins: Tuple[dict, ...]
    comparison: dict
    confident_wrong_ids: Tuple[str, ...]
    results: Tuple[ScenarioEvaluation, ...]

    def to_dict(self) -> dict:
        return {
            "dataset_schema_version": self.dataset_schema_version,
            "dataset_name": self.dataset_name,
            "split": self.split,
            "scenario_count": self.scenario_count,
            "categories": list(self.categories),
            "metrics": self.metrics,
            "calibration_bins": list(self.calibration_bins),
            "comparison": self.comparison,
            "confident_wrong_ids": list(self.confident_wrong_ids),
            "results": [
                {
                    **{key: value for key, value in result.__dict__.items()
                       if key not in ("field_results", "timing")},
                    "categories": list(result.categories),
                    "field_results": dict(result.field_results),
                    "timing": result.timing.__dict__,
                }
                for result in self.results
            ],
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2, sort_keys=True)


def _acceptable(expected_value) -> Tuple[object, ...]:
    if isinstance(expected_value, dict):
        values = expected_value.get("acceptable_values")
        if not isinstance(values, list) or not values:
            raise ValueError("acceptable_values deve ser lista não vazia")
        return tuple(values)
    if isinstance(expected_value, list):
        if not expected_value:
            raise ValueError("expectativa não pode ser lista vazia")
        return tuple(expected_value)
    return (expected_value,)


def _matches(actual, expected_value) -> bool:
    acceptable = _acceptable(expected_value)
    if isinstance(actual, str):
        actual = actual.strip().lower()
        acceptable = tuple(v.strip().lower() if isinstance(v, str) else v
                           for v in acceptable)
    return actual in acceptable


def _ratio(numerator: int, denominator: int):
    return round(numerator / denominator, 6) if denominator else None


def _percentile(values: Iterable[float], percentile: float):
    ordered = sorted(float(v) for v in values)
    if not ordered:
        return None
    if len(ordered) == 1:
        return round(ordered[0], 3)
    position = (len(ordered) - 1) * percentile
    low = math.floor(position)
    high = math.ceil(position)
    if low == high:
        return round(ordered[low], 3)
    value = ordered[low] + (ordered[high] - ordered[low]) * (position - low)
    return round(value, 3)


def load_golden_dataset(path: Path = DEFAULT_DATASET_PATH) -> Tuple[str, Tuple[GoldenScenario, ...]]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if raw.get("schema_version") != DATASET_SCHEMA_VERSION:
        raise ValueError("schema_version do dataset não suportado")
    scenarios = []
    seen = set()
    for item in raw.get("scenarios", ()):  # validação explícita: dataset é dado não confiável
        scenario_id = item.get("id")
        if not isinstance(scenario_id, str) or not scenario_id or scenario_id in seen:
            raise ValueError("id de cenário ausente ou duplicado")
        seen.add(scenario_id)
        split = item.get("split")
        if split not in ("calibration", "holdout"):
            raise ValueError("split inválido em %s" % scenario_id)
        categories = item.get("categories")
        expected = item.get("expected")
        context = item.get("context", {})
        if not isinstance(categories, list) or not categories:
            raise ValueError("categorias ausentes em %s" % scenario_id)
        if not isinstance(expected, dict) or not expected:
            raise ValueError("ground truth ausente em %s" % scenario_id)
        unknown = set(expected) - set(EVALUATED_FIELDS)
        if unknown:
            raise ValueError("campos expected desconhecidos: %s" % sorted(unknown))
        current_input = item.get("current_input")
        if not isinstance(current_input, str) or not current_input.strip():
            raise ValueError("current_input ausente em %s" % scenario_id)
        rendered = json.dumps(item, ensure_ascii=False).lower()
        if any(marker in rendered for marker in ("approvalproof", "password=", "token=")):
            raise ValueError("dado sensível proibido no dataset")
        scenarios.append(GoldenScenario(
            scenario_id=scenario_id, split=split, categories=tuple(categories),
            conversation_id=item.get("conversation_id") or "golden-" + scenario_id,
            sequence_id=item.get("sequence_id"), turn_index=int(item.get("turn_index", 1)),
            current_input=current_input, context=context, expected=expected))
    return raw.get("name", "contextual-intelligence-v1"), tuple(scenarios)


class GoldenSnapshotFactory:
    """Cria fixtures ContextSnapshot grounded, sem acessar persistência ou workspace."""

    def __init__(self, clock: Callable[[], float] = None) -> None:
        self._clock = clock or time.time

    def build(self, scenario: GoldenScenario) -> ContextSnapshot:
        context = scenario.context
        request_id = "golden:" + scenario.scenario_id
        sources = [ContextSourceRef("input:" + request_id, "current_input", request_id, "texto")]
        turns = []
        for index, item in enumerate(context.get("recent_turns", ())):
            sid = "message:%s:%d" % (scenario.scenario_id, index + 1)
            sources.append(ContextSourceRef(sid, "golden_fixture", field="texto"))
            turns.append(ContextTurn(role=item["role"], text=item["text"], source_id=sid))
        entities = []
        for index, item in enumerate(context.get("entities", ())):
            sid = "entity-source:%s:%d" % (scenario.scenario_id, index + 1)
            sources.append(ContextSourceRef(sid, "golden_fixture", field="entity"))
            entities.append(ContextEntity(
                entity_id=item["id"], entity_type=item["type"], label=item["label"],
                source_id=sid, introduced_by=sid, ordinal=item.get("ordinal"),
                binding_id=item.get("binding_id"), subtype=item.get("subtype"),
                mentions=tuple(item.get("mentions", ())), salience=int(item.get("salience", 50)),
                recency=int(item.get("recency", 50))))
        focus_data = context.get("focus", {})
        focus_sources = tuple(s.source_id for s in sources[1:])
        focus = ContextFocus(
            active_project_id=focus_data.get("active_project_id"),
            active_artifact_id=focus_data.get("active_artifact_id"),
            active_specialist=focus_data.get("active_specialist"),
            active_topic=focus_data.get("active_topic"),
            evidence_source_ids=focus_sources)
        return ContextSnapshot(
            request_id=request_id, conversation_id=scenario.conversation_id,
            created_at=float(self._clock()),
            short_term_context=ContextShortTerm(
                current_input=scenario.current_input, recent_turns=tuple(turns),
                entities=tuple(entities), focus=focus),
            long_term_memory=ContextLongTermMemory(),
            operational_state=ContextOperationalState(), source_refs=tuple(sources))


def legacy_rule_candidate(text: str) -> Optional[str]:
    """Baseline observacional do classificador legado; não executa o JarvisCore."""
    from .intent import RuleBasedIntentClassifier
    return RuleBasedIntentClassifier().classificar(text).modulo


class SemanticEvaluator:
    """Compara previsões com expectativas humanas campo a campo."""

    def __init__(self, interpreter, *, snapshot_factory=None,
                 legacy_predictor: Callable[[str], Optional[str]] = None) -> None:
        self.interpreter = interpreter
        self.snapshot_factory = snapshot_factory or GoldenSnapshotFactory()
        self.legacy_predictor = legacy_predictor

    @staticmethod
    def _actual_fields(intent: StructuredIntent) -> dict:
        resolved = [ref.resolved_entity_id for ref in intent.references
                    if ref.resolved_entity_id]
        targets = list(intent.entity_ids) + resolved
        targets.extend(v for v in (intent.target_project_id, intent.target_artifact_id) if v)
        reference_types = [ref.reference_type for ref in intent.references]
        abstention = (intent.parse_status in ABSTENTION_STATES
                      or (intent.ambiguity and intent.clarification_needed
                          and intent.parse_status in SUCCESS_PARSE_STATES))
        return {
            "intent": intent.intent,
            "domain": intent.domain,
            "action": intent.action,
            "continuation": intent.continuation,
            "reference_type": reference_types[0] if len(reference_types) == 1 else reference_types,
            "target_id": targets[0] if len(targets) == 1 else targets,
            "specialist_candidate": intent.suggested_specialist or intent.domain,
            "ambiguity": intent.ambiguity,
            "abstention": abstention,
        }

    @staticmethod
    def _field_matches(actual, expected) -> bool:
        if isinstance(actual, list):
            return any(_matches(value, expected) for value in actual)
        return _matches(actual, expected)

    def evaluate_scenario(self, scenario: GoldenScenario) -> ScenarioEvaluation:
        total_started = time.perf_counter()
        build_started = time.perf_counter()
        snapshot = self.snapshot_factory.build(scenario)
        build_ms = (time.perf_counter() - build_started) * 1000
        semantic_started = time.perf_counter()
        trace = None
        if hasattr(self.interpreter, "interpret_with_trace"):
            intent, trace = self.interpreter.interpret_with_trace(
                scenario.current_input, snapshot)
        else:
            intent = self.interpreter.interpret(scenario.current_input, snapshot)
        semantic_ms = (time.perf_counter() - semantic_started) * 1000
        evaluator_started = time.perf_counter()
        actual = self._actual_fields(intent)
        field_results = tuple(
            (field, self._field_matches(actual[field], expected))
            for field, expected in scenario.expected.items())
        correct_fields = sum(1 for _, correct in field_results if correct)
        parse_success = intent.parse_status in SUCCESS_PARSE_STATES
        scenario_correct = parse_success and correct_fields == len(field_results)
        known = {entity.entity_id for entity in snapshot.short_term_context.entities}
        hallucinated = any(ref.resolved_entity_id not in known for ref in intent.references
                           if ref.resolved_entity_id)
        expected_continuation_raw = scenario.expected.get("continuation")
        expected_continuation = None
        if expected_continuation_raw is not None:
            values = _acceptable(expected_continuation_raw)
            if len(values) == 1 and isinstance(values[0], bool):
                expected_continuation = values[0]
        false_continuation = (expected_continuation is False
                              and intent.continuation)
        expected_domain = scenario.expected.get("domain")
        topic_continuation_expected = bool(
            expected_domain is not None and expected_continuation is True)
        false_topic_switch = bool(
            topic_continuation_expected
            and not _matches(intent.domain, expected_domain))
        confident_wrong = (not scenario_correct and not actual["abstention"]
                           and intent.confidence >= CONFIDENT_WRONG_THRESHOLD)
        legacy = self.legacy_predictor(scenario.current_input) if self.legacy_predictor else None
        route_expectation = scenario.expected.get("specialist_candidate",
                                                   scenario.expected.get("domain"))
        legacy_correct = None
        semantic_candidate_correct = None
        comparison = None
        agreement = None
        if route_expectation is not None:
            normalized_expected = tuple(normalize_route(str(value))
                                        for value in _acceptable(route_expectation))
            semantic_candidate = intent.suggested_specialist or intent.domain
            semantic_candidate_correct = normalize_route(semantic_candidate) in normalized_expected
            if self.legacy_predictor is not None:
                legacy_correct = normalize_route(legacy) in normalized_expected
                agreement = normalize_route(legacy) == normalize_route(semantic_candidate)
                if legacy_correct and semantic_candidate_correct:
                    comparison = "both_correct"
                elif legacy_correct:
                    comparison = "legacy_correct_semantic_wrong"
                elif semantic_candidate_correct:
                    comparison = "semantic_correct_legacy_wrong"
                else:
                    comparison = "both_wrong"
        evaluator_ms = (time.perf_counter() - evaluator_started) * 1000
        parse_ms = float(trace.parse_ms) if trace is not None else 0.0
        expected_abstention = None
        if "abstention" in scenario.expected:
            abstention_values = _acceptable(scenario.expected["abstention"])
            if len(abstention_values) == 1 and isinstance(abstention_values[0], bool):
                expected_abstention = abstention_values[0]
        timing = EvaluationTiming(
            context_builder_ms=round(build_ms, 3), queue_delay_ms=0.0,
            semantic_interpreter_ms=round(semantic_ms, 3), parse_ms=round(parse_ms, 3),
            evaluator_ms=round(evaluator_ms, 3),
            total_shadow_ms=round((time.perf_counter() - total_started) * 1000, 3))
        return ScenarioEvaluation(
            scenario_id=scenario.scenario_id, split=scenario.split,
            categories=scenario.categories, field_results=field_results,
            applicable_fields=len(field_results), correct_fields=correct_fields,
            scenario_correct=scenario_correct, parse_success=parse_success,
            predicted_abstention=actual["abstention"],
            expected_abstention=expected_abstention,
            expected_continuation=expected_continuation,
            topic_continuation_expected=topic_continuation_expected,
            hallucinated_reference=hallucinated, false_continuation=false_continuation,
            false_topic_switch=false_topic_switch, confident_wrong=confident_wrong,
            confidence=float(intent.confidence), legacy_candidate=legacy,
            legacy_semantic_agreement=agreement, legacy_correct=legacy_correct,
            semantic_candidate_correct=semantic_candidate_correct,
            comparison_outcome=comparison, timing=timing,
            parse_status=intent.parse_status, fallback_reason=intent.fallback_reason)

    def evaluate(self, scenarios: Iterable[GoldenScenario], *, dataset_name="golden",
                 split="all") -> EvaluationReport:
        selected = tuple(s for s in scenarios if split == "all" or s.split == split)
        results = tuple(self.evaluate_scenario(s) for s in selected)
        return _aggregate(dataset_name, split, results)


def _aggregate(dataset_name: str, split: str,
               results: Tuple[ScenarioEvaluation, ...]) -> EvaluationReport:
    field_totals: Dict[str, list] = {field: [0, 0] for field in EVALUATED_FIELDS}
    for result in results:
        for field, correct in result.field_results:
            field_totals[field][1] += 1
            field_totals[field][0] += int(correct)
    expected_abstain = [r for r in results if r.expected_abstention is True]
    predicted_abstain = [r for r in results if r.predicted_abstention]
    true_abstain = [r for r in results
                    if r.predicted_abstention and r.expected_abstention is True]
    false_continuation_cases = [r for r in results if r.false_continuation]
    false_topic_switch_cases = [r for r in results if r.false_topic_switch]
    comparison = {key: 0 for key in (
        "both_correct", "legacy_correct_semantic_wrong",
        "semantic_correct_legacy_wrong", "both_wrong")}
    for result in results:
        if result.comparison_outcome:
            comparison[result.comparison_outcome] += 1
    comparison["semantic_abstained_correctly"] = len(true_abstain)
    comparison["semantic_abstained_unnecessarily"] = sum(
        1 for r in results if r.predicted_abstention and r.expected_abstention is False)
    comparison["agreement"] = sum(r.legacy_semantic_agreement is True for r in results)
    comparison["disagreement"] = sum(r.legacy_semantic_agreement is False for r in results)

    calibration_population = [r for r in results if r.parse_success]
    bins = []
    ece = 0.0
    for index, (low, high) in enumerate(CALIBRATION_BINS):
        members = [r for r in calibration_population if low <= r.confidence <= high
                   and (index == len(CALIBRATION_BINS) - 1 or r.confidence < high)]
        accuracy = _ratio(sum(r.scenario_correct for r in members), len(members))
        avg_conf = (round(statistics.mean(r.confidence for r in members), 6)
                    if members else None)
        if members and calibration_population:
            ece += (len(members) / len(calibration_population)) * abs(avg_conf - accuracy)
        bins.append({
            "range": "%.1f-%.1f" % (low, high), "count": len(members),
            "accuracy": accuracy, "average_confidence": avg_conf,
            "abstentions": sum(r.predicted_abstention for r in members),
            "errors": sum(not r.scenario_correct for r in members),
        })
    metrics = {
        "%s_accuracy" % field: _ratio(*field_totals[field])
        for field in EVALUATED_FIELDS
    }
    parse_status_counts = {}
    for result in results:
        parse_status_counts[result.parse_status] = (
            parse_status_counts.get(result.parse_status, 0) + 1)
    fallback_count = sum(result.fallback_reason is not None for result in results)
    metrics.update({
        "scenario_accuracy": _ratio(sum(r.scenario_correct for r in results), len(results)),
        "scenario_correct_count": sum(r.scenario_correct for r in results),
        "scenario_error_count": sum(not r.scenario_correct for r in results),
        "parse_success_rate": _ratio(sum(r.parse_success for r in results), len(results)),
        "parse_failure_count": sum(not r.parse_success for r in results),
        "parse_status_counts": parse_status_counts,
        "timeout_count": parse_status_counts.get("timeout", 0),
        "fallback_count": fallback_count,
        "fallback_rate": _ratio(fallback_count, len(results)),
        "hallucinated_reference_rate": _ratio(
            sum(r.hallucinated_reference for r in results), len(results)),
        "false_continuation_rate": _ratio(
            len(false_continuation_cases),
            sum(r.expected_continuation is False for r in results)),
        "false_topic_switch_rate": _ratio(
            len(false_topic_switch_cases),
            sum(r.topic_continuation_expected for r in results)),
        "confident_wrong_rate": _ratio(sum(r.confident_wrong for r in results), len(results)),
        "abstention_precision": _ratio(len(true_abstain), len(predicted_abstain)),
        "abstention_recall": _ratio(len(true_abstain), len(expected_abstain)),
        "confidence_sample_count": len(calibration_population),
        "brier_score": (round(statistics.mean(
            (r.confidence - float(r.scenario_correct)) ** 2
            for r in calibration_population), 6)
            if calibration_population else None),
        "expected_calibration_error": (round(ece, 6)
                                       if calibration_population else None),
        "target_resolution_accuracy": _ratio(*field_totals["target_id"]),
        "field_counts": {
            field: {
                "correct": field_totals[field][0],
                "applicable": field_totals[field][1],
                "errors": field_totals[field][1] - field_totals[field][0],
            }
            for field in EVALUATED_FIELDS
        },
        "category_accuracy": {
            category: _ratio(
                sum(r.scenario_correct for r in results if category in r.categories),
                sum(category in r.categories for r in results))
            for category in sorted({c for r in results for c in r.categories})
        },
        "latency_ms": {
            name: {
                "p50": _percentile((getattr(r.timing, name) for r in results), 0.50),
                "p95": _percentile((getattr(r.timing, name) for r in results), 0.95),
            }
            for name in ("context_builder_ms", "queue_delay_ms",
                         "semantic_interpreter_ms", "parse_ms", "total_shadow_ms")
        },
    })
    return EvaluationReport(
        dataset_schema_version=DATASET_SCHEMA_VERSION, dataset_name=dataset_name,
        split=split, scenario_count=len(results),
        categories=tuple(sorted({category for r in results for category in r.categories})),
        metrics=metrics, calibration_bins=tuple(bins), comparison=comparison,
        confident_wrong_ids=tuple(r.scenario_id for r in results if r.confident_wrong),
        results=results)
