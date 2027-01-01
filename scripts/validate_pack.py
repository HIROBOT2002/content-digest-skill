#!/usr/bin/env python3
"""Validate a content-works knowledge pack (JSON).

Usage:
    python validate_pack.py <pack.json> [--strict]

Exit code 0 = pass, 1 = validation errors (or warnings with --strict).
This script checks structure, mode coverage, evidence references, scoring,
ledger fields, knowledge-card fields, originality variants and quality flags.
It does NOT verify the truthfulness of the source material itself.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any

MODULES = [
    "D00_meta",
    "D01_positioning",
    "D02_world",
    "D03_theme",
    "D04_characters",
    "D05_relations",
    "D06_plot",
    "D07_opening",
    "D08_engine",
    "D09_pacing_payoffs",
    "D10_conflict_suspense",
    "D11_emotion_expectation",
    "D12_narration_style",
    "D13_chapter_craft",
    "D14_reception_data",
    "D15_tropes_transfer",
]

MODE_REQUIRED = {
    "quick": [
        "D00_meta", "D01_positioning", "D04_characters", "D06_plot",
        "D07_opening", "D09_pacing_payoffs", "D10_conflict_suspense", "D12_narration_style",
    ],
    "standard": [
        "D00_meta", "D01_positioning", "D02_world", "D03_theme", "D04_characters",
        "D05_relations", "D06_plot", "D07_opening", "D08_engine", "D09_pacing_payoffs",
        "D10_conflict_suspense", "D11_emotion_expectation", "D12_narration_style",
        "D13_chapter_craft", "D15_tropes_transfer",
    ],
    "deep": MODULES,
}

SCORE_KEYS = [
    "evidence_coverage",
    "opening_pull",
    "payoff_density",
    "expectation_tension",
    "serial_sustainability",
    "character_memorability",
    "style_distinctiveness",
    "transfer_value",
]

CARD_TYPES = {
    "world_rule", "theme", "character", "relationship", "structure", "opening",
    "serial_engine", "payoff", "conflict", "hook", "emotion", "style",
    "chapter_craft", "trope", "anti_pattern", "experiment",
}
CARD_REQUIRED = [
    "card_id", "title", "type", "one_liner", "source_refs", "tags", "target_genres",
    "applicable_stage", "fact", "mechanism", "beat_formula", "preconditions",
    "payoff_or_effect", "risks", "original_variants", "transfer_prompt",
    "novelty", "reusability", "confidence", "status",
]
CARD_MIN_COUNT = {"quick": 3, "standard": 6, "deep": 12, "targeted": 1}
VARIANT_MIN_COUNT = {"quick": 1, "standard": 1, "deep": 2, "targeted": 1}

LEDGER_KEYS = {
    "promise_ledger": ["promise", "made_at", "status"],
    "character_arc": ["character", "initial_state", "desire", "flaw", "key_choice", "cost", "end_state"],
    "volume_structure": ["volume", "goal", "new_elements", "climax", "exit_state", "next_hook"],
    "payoff_ledger": ["type", "setup", "obstacle", "payoff", "witnesses", "cost", "aftertaste", "intensity"],
    "suspense_foreshadow": ["question", "status"],
    "chapter_blueprints": ["ref", "opening_hook", "scene_goal", "turn", "payoff_or_progress", "closing_hook"],
}
LEDGER_MIN_NONEMPTY = {"quick": 3, "standard": 6, "deep": 6, "targeted": 2}
PROMISE_STATUS = {"open", "partial", "fulfilled", "broken", "deferred"}
THREAD_STATUS = {"open", "partial", "closed", "abandoned"}
COMPLETION = {"full", "partial", "sample"}
SPOILER = {"none", "partial", "full"}
SOURCE_TYPES = {"novel", "film", "tv", "anime", "comic", "other"}
CONFIDENCE = {"high", "medium", "low"}
CARD_STATUS = {"draft", "verified", "adopted", "retired"}

REF_PATTERN = re.compile(r"S-\d{2,}")
DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def is_int_1_5(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 5


def non_empty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def non_empty_str_list(value: Any) -> bool:
    return isinstance(value, list) and len(value) > 0 and all(non_empty_str(x) for x in value)


def collect_refs(value: Any, found: set[str]) -> None:
    if isinstance(value, dict):
        for item in value.values():
            collect_refs(item, found)
    elif isinstance(value, list):
        for item in value:
            collect_refs(item, found)
    elif isinstance(value, str):
        for match in REF_PATTERN.findall(value):
            found.add(match)


def validate_pack(pack: Any) -> tuple[list[str], list[str], dict[str, Any]]:
    errors: list[str] = []
    warnings: list[str] = []
    stats: dict[str, Any] = {}

    if not isinstance(pack, dict):
        return ["顶层必须是 JSON 对象。"], warnings, stats

    # ---------- top-level ----------
    required_top = [
        "schema_version", "pack_id", "created_at", "mode", "source",
        "scores", "modules", "knowledge_cards", "ledgers", "quality_check",
    ]
    for key in required_top:
        if key not in pack:
            errors.append(f"顶层缺少字段：{key}")

    if pack.get("schema_version") != "1.0":
        errors.append("schema_version 必须为字符串 '1.0'。")
    if not non_empty_str(pack.get("pack_id")):
        errors.append("pack_id 必须为非空字符串。")
    created_at = pack.get("created_at", "")
    if not isinstance(created_at, str) or not DATE_PATTERN.match(created_at):
        errors.append("created_at 必须为 YYYY-MM-DD 格式。")
    else:
        try:
            date.fromisoformat(created_at)
        except ValueError:
            errors.append(f"created_at 不是有效日期：{created_at}")

    mode = pack.get("mode")
    if mode not in CARD_MIN_COUNT:
        errors.append("mode 必须为 quick / standard / deep / targeted 之一。")
        mode = None

    # ---------- source ----------
    source = pack.get("source")
    evidence_refs: set[str] = set()
    if not isinstance(source, dict):
        errors.append("source 必须是对象。")
    else:
        for key in ["work_id", "title", "creator", "source_type", "coverage", "materials", "evidence_index"]:
            if key not in source:
                errors.append(f"source 缺少字段：{key}")
        for key in ["work_id", "title", "creator"]:
            if not non_empty_str(source.get(key)):
                errors.append(f"source.{key} 必须为非空字符串。")
        if source.get("source_type") not in SOURCE_TYPES:
            errors.append(f"source.source_type 非法：{source.get('source_type')!r}")
        coverage = source.get("coverage")
        if not isinstance(coverage, dict):
            errors.append("source.coverage 必须是对象。")
        else:
            for key in ["covered", "omitted", "completion", "spoiler_level"]:
                if key not in coverage:
                    errors.append(f"source.coverage 缺少字段：{key}")
            if not isinstance(coverage.get("covered"), list):
                errors.append("source.coverage.covered 必须是数组。")
            if not isinstance(coverage.get("omitted"), list):
                errors.append("source.coverage.omitted 必须是数组。")
            if coverage.get("completion") not in COMPLETION:
                errors.append("source.coverage.completion 必须为 full / partial / sample。")
            if coverage.get("spoiler_level") not in SPOILER:
                errors.append("source.coverage.spoiler_level 必须为 none / partial / full。")
        materials = source.get("materials")
        if not isinstance(materials, list) or not all(isinstance(x, str) for x in materials):
            errors.append("source.materials 必须是字符串数组（可为空数组）。")
        elif len(materials) == 0:
            warnings.append("source.materials 为空：请说明材料来源；无材料时写明“无材料（模型知识）”。")
        evidence_index = source.get("evidence_index")
        if not isinstance(evidence_index, list):
            errors.append("source.evidence_index 必须是数组。")
        else:
            for i, item in enumerate(evidence_index, 1):
                if not isinstance(item, dict):
                    errors.append(f"evidence_index[{i}] 必须是对象。")
                    continue
                for key in ["ref", "locator", "note", "confidence"]:
                    if key not in item:
                        errors.append(f"evidence_index[{i}] 缺少字段：{key}")
                ref = item.get("ref")
                if not isinstance(ref, str) or not REF_PATTERN.fullmatch(ref):
                    errors.append(f"evidence_index[{i}].ref 需形如 S-001，当前为 {ref!r}")
                elif ref in evidence_refs:
                    errors.append(f"evidence_index 中 ref 重复：{ref}")
                else:
                    evidence_refs.add(ref)
                if not non_empty_str(item.get("locator")):
                    errors.append(f"evidence_index[{i}].locator 必须为非空字符串。")
                if not non_empty_str(item.get("note")):
                    errors.append(f"evidence_index[{i}].note 必须为非空字符串。")
                if item.get("confidence") not in CONFIDENCE:
                    errors.append(f"evidence_index[{i}].confidence 必须为 high / medium / low。")
                quote = item.get("quote")
                if quote not in (None, "") and (not isinstance(quote, str) or len(quote) > 30):
                    errors.append(f"evidence_index[{i}].quote 若填写，须为不超过 30 字的字符串。")

    # ---------- scores ----------
    scores = pack.get("scores")
    overall: float | None = None
    score_values: dict[str, int] = {}
    if not isinstance(scores, dict):
        errors.append("scores 必须是对象。")
    else:
        dims = scores.get("dimensions")
        if not isinstance(dims, dict):
            errors.append("scores.dimensions 必须是对象。")
        else:
            for key in SCORE_KEYS:
                item = dims.get(key)
                if not isinstance(item, dict):
                    errors.append(f"scores.dimensions.{key} 必须是含 score/rationale 的对象。")
                    continue
                score = item.get("score")
                if not is_int_1_5(score):
                    errors.append(f"scores.dimensions.{key}.score 必须为 1–5 的整数。")
                else:
                    score_values[key] = score
                if not non_empty_str(item.get("rationale")) or len(item.get("rationale", "").strip()) < 4:
                    errors.append(f"scores.dimensions.{key}.rationale 必须为至少 4 个字符的理由。")
            extra = set(dims) - set(SCORE_KEYS)
            if extra:
                warnings.append(f"scores.dimensions 含未识别键（已忽略）：{sorted(extra)}")
        if "overall" not in scores:
            errors.append("scores 缺少字段：overall")
        elif not is_number(scores.get("overall")) or not (1 <= float(scores["overall"]) <= 5):
            errors.append("scores.overall 必须为 1–5 的数字。")
        else:
            overall = round(float(scores["overall"]), 3)
        if "notes" in scores and not isinstance(scores["notes"], str):
            errors.append("scores.notes 必须是字符串。")

        if len(score_values) == len(SCORE_KEYS):
            mean = sum(score_values.values()) / len(SCORE_KEYS)
            stats["mean_score"] = round(mean, 3)
            if overall is not None and abs(overall - round(mean, 1)) > 0.06:
                errors.append(f"scores.overall={overall} 与 8 项平均分 {mean:.2f}（应约为 {round(mean, 1)}）不一致。")
            if score_values.get("evidence_coverage", 5) < 3 and overall is not None and overall > 4.0 + 1e-9:
                errors.append("evidence_coverage < 3 时，scores.overall 不得高于 4.0。")

    # ---------- modules ----------
    modules = pack.get("modules")
    valid_module_count = 0
    if not isinstance(modules, dict):
        errors.append("modules 必须是对象。")
    else:
        unknown_modules = set(modules) - set(MODULES)
        if unknown_modules:
            warnings.append(f"modules 含未识别键（不参与模式校验）：{sorted(unknown_modules)}")
        for key in modules:
            if key not in MODULES:
                continue
            mod = modules[key]
            if not isinstance(mod, dict):
                errors.append(f"modules.{key} 必须是对象。")
                continue
            valid_module_count += 1
            for field in ["summary", "data", "strengths", "risks", "transferable_lessons", "evidence_refs", "confidence"]:
                if field not in mod:
                    errors.append(f"modules.{key} 缺少字段：{field}")
            if not non_empty_str(mod.get("summary")) or len(mod.get("summary", "").strip()) < 15:
                errors.append(f"modules.{key}.summary 必须为至少 15 个字符的判断性摘要。")
            if not isinstance(mod.get("data"), dict) or len(mod.get("data", {})) == 0:
                errors.append(f"modules.{key}.data 必须为非空对象。")
            for field in ["strengths", "risks", "transferable_lessons"]:
                if not non_empty_str_list(mod.get(field)):
                    errors.append(f"modules.{key}.{field} 必须为非空字符串数组（至少 1 条）。")
            refs = mod.get("evidence_refs")
            if not isinstance(refs, list) or not all(isinstance(x, str) for x in refs):
                errors.append(f"modules.{key}.evidence_refs 必须是字符串数组。")
            else:
                for ref in refs:
                    if ref not in evidence_refs:
                        errors.append(f"modules.{key}.evidence_refs 引用了不存在的证据：{ref}")
                if len(refs) == 0:
                    if mode in {"standard", "deep"}:
                        errors.append(f"modules.{key}.evidence_refs 在 {mode} 模式下不得为空（无材料请用 quick/targeted）。")
                    elif mod.get("confidence") == "high":
                        warnings.append(f"modules.{key} 无证据引用但 confidence=high，建议降为 medium/low。")
            if mod.get("confidence") not in CONFIDENCE:
                errors.append(f"modules.{key}.confidence 必须为 high / medium / low。")

        if mode in {"quick", "standard", "deep"}:
            missing = [k for k in MODE_REQUIRED[mode] if k not in modules]
            if missing:
                errors.append(f"{mode} 模式缺少必做模块：{', '.join(missing)}")
        elif mode == "targeted":
            present_valid = [k for k in modules if k in MODULES]
            if not present_valid:
                errors.append("targeted 模式至少需要 1 个有效模块键（D00–D15）。")

    stats["module_count"] = valid_module_count

    # ---------- ledgers ----------
    ledgers = pack.get("ledgers")
    nonempty_ledgers = 0
    if not isinstance(ledgers, dict):
        errors.append("ledgers 必须是对象。")
    else:
        for ledger_key in LEDGER_KEYS:
            if ledger_key not in ledgers:
                errors.append(f"ledgers 缺少键：{ledger_key}")
                continue
            items = ledgers[ledger_key]
            if not isinstance(items, list):
                errors.append(f"ledgers.{ledger_key} 必须是数组。")
                continue
            if len(items) > 0:
                nonempty_ledgers += 1
            for i, item in enumerate(items, 1):
                ctx = f"ledgers.{ledger_key}[{i}]"
                if not isinstance(item, dict):
                    errors.append(f"{ctx} 必须是对象。")
                    continue
                for field in LEDGER_KEYS[ledger_key]:
                    if field not in item:
                        errors.append(f"{ctx} 缺少字段：{field}")
                if ledger_key == "promise_ledger" and item.get("status") not in PROMISE_STATUS:
                    errors.append(f"{ctx}.status 必须为 {sorted(PROMISE_STATUS)} 之一。")
                if ledger_key == "suspense_foreshadow":
                    status = item.get("status")
                    if status not in THREAD_STATUS:
                        errors.append(f"{ctx}.status 必须为 {sorted(THREAD_STATUS)} 之一。")
                    if status == "abandoned" and not non_empty_str(item.get("abandon_reason")):
                        errors.append(f"{ctx} 状态为 abandoned，必须填写 abandon_reason。")
                if ledger_key == "payoff_ledger":
                    if not is_int_1_5(item.get("intensity")):
                        errors.append(f"{ctx}.intensity 必须为 1–5 的整数。")
                    if not isinstance(item.get("witnesses"), list):
                        errors.append(f"{ctx}.witnesses 必须为数组（可为空数组）。")

        if mode in LEDGER_MIN_NONEMPTY and nonempty_ledgers < LEDGER_MIN_NONEMPTY[mode]:
            errors.append(
                f"{mode} 模式至少需要 {LEDGER_MIN_NONEMPTY[mode]} 张非空账本；当前 {nonempty_ledgers} 张。"
            )

    stats["nonempty_ledgers"] = nonempty_ledgers

    # ---------- knowledge cards ----------
    cards = pack.get("knowledge_cards")
    if not isinstance(cards, list):
        errors.append("knowledge_cards 必须是数组。")
    else:
        if mode is not None:
            min_cards = CARD_MIN_COUNT[mode]
            if len(cards) < min_cards:
                errors.append(f"{mode} 模式至少需要 {min_cards} 张知识卡；当前 {len(cards)} 张。")
        seen_card_ids: set[str] = set()
        for i, card in enumerate(cards, 1):
            ctx = f"knowledge_cards[{i}]"
            if not isinstance(card, dict):
                errors.append(f"{ctx} 必须是对象。")
                continue
            for field in CARD_REQUIRED:
                if field not in card:
                    errors.append(f"{ctx} 缺少字段：{field}")
            card_id = card.get("card_id")
            if not non_empty_str(card_id):
                errors.append(f"{ctx}.card_id 必须为非空字符串。")
            elif card_id in seen_card_ids:
                errors.append(f"card_id 重复：{card_id}")
            else:
                seen_card_ids.add(card_id)
            for field in ["title", "one_liner", "fact", "mechanism", "beat_formula", "payoff_or_effect", "transfer_prompt"]:
                if not non_empty_str(card.get(field)):
                    errors.append(f"{ctx}.{field} 必须为非空字符串。")
            if card.get("type") not in CARD_TYPES:
                errors.append(f"{ctx}.type 非法：{card.get('type')!r}")
            if card.get("confidence") not in CONFIDENCE:
                errors.append(f"{ctx}.confidence 必须为 high / medium / low。")
            if card.get("status") not in CARD_STATUS:
                errors.append(f"{ctx}.status 必须为 draft / verified / adopted / retired。")
            for field in ["tags", "target_genres", "applicable_stage"]:
                if not non_empty_str_list(card.get(field)):
                    errors.append(f"{ctx}.{field} 必须为非空字符串数组。")
            for field in ["preconditions", "risks"]:
                if not non_empty_str_list(card.get(field)):
                    errors.append(f"{ctx}.{field} 必须为非空字符串数组（至少 1 条）。")
            for field in ["novelty", "reusability"]:
                if not is_int_1_5(card.get(field)):
                    errors.append(f"{ctx}.{field} 必须为 1–5 的整数。")
            refs = card.get("source_refs")
            if not isinstance(refs, list) or not all(isinstance(x, str) for x in refs):
                errors.append(f"{ctx}.source_refs 必须是字符串数组。")
            else:
                for ref in refs:
                    if ref not in evidence_refs:
                        errors.append(f"{ctx}.source_refs 引用了不存在的证据：{ref}")
                if len(refs) == 0:
                    if mode in {"standard", "deep"}:
                        errors.append(f"{ctx}.source_refs 在 {mode} 模式下不得为空。")
                    elif card.get("confidence") == "high":
                        warnings.append(f"{ctx} 无证据引用但 confidence=high，建议降为 medium/low。")

            variants = card.get("original_variants")
            if not isinstance(variants, list) or len(variants) == 0:
                errors.append(f"{ctx}.original_variants 必须为非空数组。")
            else:
                need = VARIANT_MIN_COUNT.get(mode or "standard", 1)
                if len(variants) < need:
                    errors.append(f"{ctx}.original_variants 在 {mode} 模式下至少需要 {need} 个变体。")
                for j, variant in enumerate(variants, 1):
                    vctx = f"{ctx}.original_variants[{j}]"
                    if not isinstance(variant, dict):
                        errors.append(f"{vctx} 必须是对象。")
                        continue
                    if not non_empty_str(variant.get("variant_name")):
                        errors.append(f"{vctx}.variant_name 必须为非空字符串。")
                    if not non_empty_str(variant.get("sketch")):
                        errors.append(f"{vctx}.sketch 必须为非空字符串。")
                    changed = variant.get("changed_elements")
                    if not non_empty_str_list(changed):
                        errors.append(f"{vctx}.changed_elements 必须为非空字符串数组。")
                    else:
                        cleaned = [x.strip() for x in changed]
                        if len(set(cleaned)) < 3:
                            errors.append(f"{vctx}.changed_elements 至少需要 3 个不重复的核心要素。")
                        elif len(set(cleaned)) != len(cleaned):
                            warnings.append(f"{vctx}.changed_elements 存在重复项，请去重。")

    stats["card_count"] = len(cards) if isinstance(cards, list) else 0

    # ---------- global reference scan ----------
    if evidence_refs:
        scan_value = {k: v for k, v in pack.items() if k != "source"}
        found: set[str] = set()
        collect_refs(scan_value, found)
        missing_refs = sorted(found - evidence_refs)
        if missing_refs:
            errors.append(f"正文/字段中出现但未在 evidence_index 定义的引用：{', '.join(missing_refs)}")

    # ---------- quality_check ----------
    qc = pack.get("quality_check")
    if not isinstance(qc, dict):
        errors.append("quality_check 必须是对象。")
    else:
        for field in ["evidence_ok", "originality_ok", "data_verified", "notes"]:
            if field not in qc:
                errors.append(f"quality_check 缺少字段：{field}")
        for field in ["evidence_ok", "originality_ok", "data_verified"]:
            if not isinstance(qc.get(field), bool):
                errors.append(f"quality_check.{field} 必须为布尔值。")
        if not isinstance(qc.get("notes"), str):
            errors.append("quality_check.notes 必须为字符串（可为空串）。")
        if qc.get("evidence_ok") is not True:
            errors.append("quality_check.evidence_ok 必须为 true；未通过请先修复证据。")
        if qc.get("originality_ok") is not True:
            errors.append("quality_check.originality_ok 必须为 true；未通过请先修复原创变体。")

    return errors, warnings, stats


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    parser = argparse.ArgumentParser(description="Validate a content-works knowledge pack JSON.")
    parser.add_argument("json_file", help="Path to the knowledge pack JSON file")
    parser.add_argument("--strict", action="store_true", help="Treat warnings as errors")
    args = parser.parse_args()

    path = Path(args.json_file)
    if not path.exists():
        print(f"ERROR: file not found: {path}", file=sys.stderr)
        return 1
    try:
        pack = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"ERROR: invalid JSON: {exc}", file=sys.stderr)
        return 1

    errors, warnings, stats = validate_pack(pack)

    for w in warnings:
        print(f"WARN: {w}")
    for e in errors:
        print(f"ERROR: {e}")

    if errors or (args.strict and warnings):
        print(
            f"\nFAILED: {len(errors)} error(s), {len(warnings)} warning(s).",
            file=sys.stderr,
        )
        return 1

    summary = (
        f"PASS: mode={pack.get('mode')}, modules={stats.get('module_count', 0)}, "
        f"cards={stats.get('card_count', 0)}, ledgers={stats.get('nonempty_ledgers', 0)}/6, "
        f"mean_score={stats.get('mean_score', 'n/a')}"
    )
    print(summary)
    if warnings:
        print(f"({len(warnings)} warning(s); rerun with --strict to fail on warnings)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
