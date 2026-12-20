"""Base interfaces for Centerfold's multi-stage source classification pipeline."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class ClassificationInput:
    """Normalized metadata bundle extracted from /media/_Inbox/<job_id>/ sidecars and filenames."""

    filename: str
    source_url: str | None = None
    title: str | None = None
    description: str | None = None
    tags: list[str] = field(default_factory=list)
    extra_metadata: dict[str, Any] = field(default_factory=dict)
    hint_person_name: str | None = None
    local_file_path: str | None = None


@dataclass(slots=True)
class ClassificationResult:
    """Outcome of a classification stage identifying the source and clean archive filename."""

    source_slug: str | None
    source_name: str | None
    source_category: str | None
    stage: str
    confidence: float
    matched_rule: str | None = None
    matched_reason: str | None = None
    clean_filename: str | None = None


class ClassificationStage(ABC):
    """Abstract contract for an ordered classification stage."""

    stage_name: str

    @abstractmethod
    async def classify(self, item: ClassificationInput) -> ClassificationResult | None:
        """Return a ClassificationResult if matched, or None to fall through to the next stage."""


class Stage2LLMClassifierHook(ClassificationStage):
    """
    Extension point for Stage 2 LLM-based metadata classification.
    Override classify() in a concrete plugin to resolve ambiguous titles/descriptions
    when Stage 1 deterministic rules return no match.
    """

    stage_name = "stage2_llm"

    async def classify(self, item: ClassificationInput) -> ClassificationResult | None:
        return None


class Stage3OCRWatermarkHook(ClassificationStage):
    """
    Extension point for Stage 3 OCR / watermark detection on image/video frames.
    Override classify() in a concrete plugin to inspect item.local_file_path when
    Stage 1 and Stage 2 cannot attribute the source.
    """

    stage_name = "stage3_ocr"

    async def classify(self, item: ClassificationInput) -> ClassificationResult | None:
        return None
