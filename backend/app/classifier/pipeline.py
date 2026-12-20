"""Ordered multi-stage classification pipeline runner with clean Stage 2 & Stage 3 hooks."""

from __future__ import annotations

from typing import Any

from app.classifier.base import (
    ClassificationInput,
    ClassificationResult,
    ClassificationStage,
    Stage2LLMClassifierHook,
    Stage3OCRWatermarkHook,
)
from app.classifier.stage1_rules import Stage1RulesClassifier, build_clean_filename


class ClassificationPipeline:
    """Runs Stage 1 (rules) -> Stage 2 (LLM title parser hook) -> Stage 3 (OCR/watermark hook) in sequence."""

    def __init__(
        self,
        stage1: Stage1RulesClassifier,
        stage2: ClassificationStage | None = None,
        stage3: ClassificationStage | None = None,
        min_confidence: float = 0.65,
    ) -> None:
        self.stage1 = stage1
        self.stage2: ClassificationStage = stage2 or Stage2LLMClassifierHook()
        self.stage3: ClassificationStage = stage3 or Stage3OCRWatermarkHook()
        self.min_confidence = min_confidence

    @property
    def stages(self) -> list[ClassificationStage]:
        return [self.stage1, self.stage2, self.stage3]

    def set_stage2(self, stage: ClassificationStage) -> None:
        """Attach a concrete Stage 2 LLM title/metadata classifier plugin."""
        self.stage2 = stage

    def set_stage3(self, stage: ClassificationStage) -> None:
        """Attach a concrete Stage 3 OCR/watermark detector plugin."""
        self.stage3 = stage

    @property
    def active_stage_names(self) -> list[str]:
        return [stage.stage_name for stage in self.stages]

    def describe_stages(self) -> list[dict[str, Any]]:
        """Describe active and extension-hook stages for observability."""
        return [
            {
                "stage": self.stage1.stage_name,
                "active": True,
                "kind": "deterministic_yaml_rules",
                "rule_count": len(self.stage1.rules),
            },
            {
                "stage": self.stage2.stage_name,
                "active": not isinstance(self.stage2, Stage2LLMClassifierHook),
                "kind": "llm_title_parser_hook",
            },
            {
                "stage": self.stage3.stage_name,
                "active": not isinstance(self.stage3, Stage3OCRWatermarkHook),
                "kind": "ocr_watermark_hook",
            },
        ]

    async def classify(self, item: ClassificationInput) -> ClassificationResult:
        """Evaluate all configured stages and return the first confident attribution."""
        for stage in self.stages:
            result = await stage.classify(item)
            if result is not None and result.confidence >= self.min_confidence:
                if not result.clean_filename:
                    result.clean_filename = build_clean_filename(item.filename, result.source_name)
                return result

        return ClassificationResult(
            source_slug=None,
            source_name=None,
            source_category=None,
            stage="unclassified",
            confidence=0.0,
            matched_rule=None,
            matched_reason="No Stage 1 rule matched; routed to _General or _Unsorted",
            clean_filename=build_clean_filename(item.filename, None),
        )
