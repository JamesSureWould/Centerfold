"""Extensible multi-stage media source classification pipeline."""

from app.classifier.base import (
    ClassificationInput,
    ClassificationResult,
    ClassificationStage,
    Stage2LLMClassifierHook,
    Stage3OCRWatermarkHook,
)
from app.classifier.pipeline import ClassificationPipeline
from app.classifier.stage1_rules import SourceRule, Stage1RulesClassifier

__all__ = [
    "ClassificationInput",
    "ClassificationPipeline",
    "ClassificationResult",
    "ClassificationStage",
    "SourceRule",
    "Stage1RulesClassifier",
    "Stage2LLMClassifierHook",
    "Stage3OCRWatermarkHook",
]
