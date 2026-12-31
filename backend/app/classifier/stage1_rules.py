"""Stage 1 deterministic classifier backed by /config/sources.yaml with YAML validation."""

from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

try:
    import yaml
except ImportError:  # pragma: no cover - PyYAML is always installed in Docker runtime
    yaml = None  # type: ignore[assignment]

from app.classifier.base import ClassificationInput, ClassificationResult, ClassificationStage
from app.storage import sanitize_filename, sanitize_path_segment

_SLUG_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_ALLOWED_CATEGORIES = frozenset({"publication", "social", "creator", "event", "studio", "general", "other"})

# Aggregator / mirror sites that host or repost media rather than being the original source
AGGREGATOR_HOSTS = frozenset({
    "reddit.com",
    "old.reddit.com",
    "redd.it",
    "i.redd.it",
    "v.redd.it",
    "babepedia.com",
    "boobpedia.com",
    "imgur.com",
    "i.imgur.com",
    "redgifs.com",
    "imagefap.com",
    "bellazon.com",
})

AGGREGATOR_SOURCE_SLUGS = frozenset({
    "reddit",
    "babepedia",
    "boobpedia",
    "imgur",
    "redgifs",
    "imagefap",
    "bellazon",
    "default",
})


def is_aggregator_host(host: str | None) -> bool:
    clean = (host or "").strip().lower()
    if not clean:
        return False
    return any(_host_matches(clean, dom) for dom in AGGREGATOR_HOSTS)


def is_aggregator_source_name(name: str | None) -> bool:
    clean = re.sub(r"[^a-z0-9]+", "", (name or "").strip().lower())
    return clean in AGGREGATOR_SOURCE_SLUGS


def is_specific_source_name(name: str | None) -> bool:
    """Return True when name represents a real original publication, studio, or first-party platform."""
    raw = (name or "").strip()
    if not raw:
        return False
    low = raw.lower()
    if low in ("gallery", "_general", "general", "unknown", "none", "n/a", "unclassified"):
        return False
    return not is_aggregator_source_name(raw)


def _clean_explicit_origin_source(raw: str | None) -> str | None:
    """Sanitize an explicit studio/publication/credit string (e.g. Stash studio or Babepedia gallery source)."""
    if not raw:
        return None
    cleaned = re.sub(r"\s+", " ", str(raw)).strip(" -–—|:;,./")
    if len(cleaned) < 2 or len(cleaned) > 80:
        return None
    if not is_specific_source_name(cleaned):
        return None
    return sanitize_path_segment(cleaned, fallback="") or None


@dataclass(slots=True)
class SourceRule:
    slug: str
    name: str
    category: str = "publication"
    priority: int = 50
    domains: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    patterns: list[str] = field(default_factory=list)
    compiled_patterns: list[re.Pattern[str]] = field(default_factory=list, repr=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "slug": self.slug,
            "name": self.name,
            "category": self.category,
            "priority": self.priority,
            "domains": list(self.domains),
            "keywords": list(self.keywords),
            "patterns": list(self.patterns),
        }


def _extract_host(url: str | None) -> str:
    if not url:
        return ""
    try:
        parsed = urlparse(url.strip())
        return (parsed.hostname or "").lower()
    except ValueError:
        return ""


def _host_matches(host: str, domain: str) -> bool:
    clean_domain = domain.strip().lower().lstrip(".")
    if not host or not clean_domain:
        return False
    return host == clean_domain or host.endswith(f".{clean_domain}")


def build_clean_filename(original_filename: str, source_name: str | None) -> str:
    """Produce a clean, human-readable filename prefixed with the matched source if absent."""
    safe_orig = sanitize_filename(original_filename)
    path_obj = Path(safe_orig)
    stem = path_obj.stem
    ext = path_obj.suffix

    # Normalize noisy underscores/multiple hyphens into clean spaces
    clean_stem = re.sub(r"[_\s]+", " ", stem).strip(" -")
    clean_stem = sanitize_path_segment(clean_stem, fallback="media")

    if source_name:
        safe_source = sanitize_path_segment(source_name, fallback="")
        if safe_source and not clean_stem.lower().startswith(safe_source.lower()):
            return sanitize_filename(f"{safe_source} {clean_stem}{ext}")
    return sanitize_filename(f"{clean_stem}{ext}")


def parse_and_validate_sources_yaml(raw_yaml: str) -> tuple[list[SourceRule], list[str], list[str]]:
    """
    Safely parse and validate sources.yaml text.
    Returns (parsed_rules, errors, warnings).
    """
    errors: list[str] = []
    warnings: list[str] = []

    if not raw_yaml or not raw_yaml.strip():
        return [], ["YAML content is empty. Provide a top-level 'version' and 'rules' list."], []

    if len(raw_yaml.encode("utf-8")) > 512 * 1024:
        return [], ["sources.yaml exceeds maximum allowed size (512 KB)."], []

    if yaml is None:
        return [], ["PyYAML is not installed in this Python environment."], []

    try:
        loaded = yaml.safe_load(raw_yaml)
    except yaml.YAMLError as exc:
        return [], [f"YAML syntax error: {exc}"], []

    if not isinstance(loaded, dict):
        return [], ["Top-level YAML document must be a mapping containing 'rules'."], []

    raw_rules = loaded.get("rules")
    if not isinstance(raw_rules, list):
        return [], ["Top-level 'rules' key must be a list of rule mappings."], []

    seen_slugs: set[str] = set()
    parsed: list[SourceRule] = []

    for idx, entry in enumerate(raw_rules, start=1):
        label = f"Rule #{idx}"
        if not isinstance(entry, dict):
            errors.append(f"{label}: expected a mapping, got {type(entry).__name__}.")
            continue

        slug = str(entry.get("slug") or "").strip().lower()
        name = str(entry.get("name") or "").strip()
        if not slug:
            errors.append(f"{label}: missing required 'slug'.")
            continue
        if not _SLUG_PATTERN.fullmatch(slug):
            errors.append(
                f"{label} ('{slug}'): slug must be lowercase alphanumeric with hyphens/underscores (max 64 chars)."
            )
            continue
        if slug in seen_slugs:
            errors.append(f"{label}: duplicate slug '{slug}'.")
            continue
        if not name:
            errors.append(f"{label} ('{slug}'): missing required 'name'.")
            continue

        category = str(entry.get("category") or "publication").strip().lower()
        if category not in _ALLOWED_CATEGORIES:
            warnings.append(
                f"{label} ('{slug}'): non-standard category '{category}' (recommended: publication, social, creator, event)."
            )

        raw_priority = entry.get("priority", 50)
        try:
            priority = int(raw_priority)
        except (TypeError, ValueError):
            errors.append(f"{label} ('{slug}'): priority must be an integer, got '{raw_priority}'.")
            continue

        raw_domains = entry.get("domains", [])
        raw_keywords = entry.get("keywords", [])
        raw_patterns = entry.get("patterns", [])
        if not isinstance(raw_domains, list) or not isinstance(raw_keywords, list) or not isinstance(raw_patterns, list):
            errors.append(f"{label} ('{slug}'): domains, keywords, and patterns must each be a list.")
            continue

        domains = [str(d).strip().lower() for d in raw_domains if str(d).strip()]
        keywords = [str(k).strip().lower() for k in raw_keywords if str(k).strip()]
        patterns = [str(p) for p in raw_patterns if str(p).strip()]

        compiled: list[re.Pattern[str]] = []
        for p_idx, pat in enumerate(patterns, start=1):
            if len(pat) > 500:
                errors.append(f"{label} ('{slug}'): pattern #{p_idx} exceeds 500 characters.")
                continue
            try:
                compiled.append(re.compile(pat))
            except re.error as exc:
                errors.append(f"{label} ('{slug}'): invalid regex pattern #{p_idx} '{pat}': {exc}")

        if not domains and not keywords and not patterns:
            warnings.append(f"{label} ('{slug}'): has no domains, keywords, or regex patterns and will never match.")

        seen_slugs.add(slug)
        parsed.append(
            SourceRule(
                slug=slug,
                name=name,
                category=category,
                priority=priority,
                domains=domains,
                keywords=keywords,
                patterns=patterns,
                compiled_patterns=compiled,
            )
        )

    parsed.sort(key=lambda r: (-r.priority, r.name.lower()))
    return parsed, errors, warnings


class Stage1RulesClassifier(ClassificationStage):
    """Deterministic regex, keyword, and domain classifier driven by /config/sources.yaml."""

    stage_name = "stage1_rules"

    def __init__(self, sources_yaml_path: Path) -> None:
        self.sources_yaml_path = sources_yaml_path.resolve()
        self._rules: list[SourceRule] = []
        self._last_mtime: float = -1.0
        self.reload_if_changed()

    @property
    def rules(self) -> list[SourceRule]:
        self.reload_if_changed()
        return list(self._rules)

    def resolve_canonical_source(self, raw_name: str | None) -> tuple[str | None, str]:
        """
        Normalize a slug or explicit source string (e.g. 'instagram' -> ('Instagram', 'social'),
        'playboy plus' -> ('Playboy', 'publication')). Returns (None, 'general') for aggregators/Gallery.
        """
        self.reload_if_changed()
        clean = _clean_explicit_origin_source(raw_name)
        if not clean:
            return None, "general"
        low = clean.lower()
        norm_slug = re.sub(r"[^a-z0-9]+", "-", low).strip("-")
        for rule in self._rules:
            if rule.slug in AGGREGATOR_SOURCE_SLUGS or is_aggregator_source_name(rule.name):
                continue
            if rule.slug == norm_slug or rule.name.lower() == low:
                return rule.name, rule.category
        for rule in self._rules:
            if rule.slug in AGGREGATOR_SOURCE_SLUGS or is_aggregator_source_name(rule.name):
                continue
            for pat in rule.compiled_patterns:
                if pat.search(clean):
                    return rule.name, rule.category
            for kw in rule.keywords:
                if kw and kw in low:
                    return rule.name, rule.category
        return clean, "publication"

    def read_raw_yaml(self) -> str:
        if not self.sources_yaml_path.exists():
            return "version: 1\nrules: []\n"
        return self.sources_yaml_path.read_text(encoding="utf-8")

    def validate_yaml(self, raw_yaml: str) -> dict[str, Any]:
        parsed, errors, warnings = parse_and_validate_sources_yaml(raw_yaml)
        return {
            "valid": len(errors) == 0,
            "errors": errors,
            "warnings": warnings,
            "rule_count": len(parsed),
            "rules": [r.to_dict() for r in parsed],
        }

    def save_raw_yaml(self, raw_yaml: str) -> dict[str, Any]:
        """Validate and atomically write /config/sources.yaml, then hot-reload rules."""
        parsed, errors, warnings = parse_and_validate_sources_yaml(raw_yaml)
        if errors:
            raise ValueError("; ".join(errors))

        self.sources_yaml_path.parent.mkdir(parents=True, exist_ok=True)
        normalized = raw_yaml if raw_yaml.endswith("\n") else f"{raw_yaml}\n"

        fd, tmp_name = tempfile.mkstemp(prefix=".sources_yaml_", dir=str(self.sources_yaml_path.parent))
        os.close(fd)
        tmp_path = Path(tmp_name)
        try:
            tmp_path.write_text(normalized, encoding="utf-8")
            os.chmod(tmp_path, 0o644)
            os.replace(tmp_path, self.sources_yaml_path)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise

        self._rules = parsed
        self._last_mtime = self.sources_yaml_path.stat().st_mtime
        return {
            "valid": True,
            "errors": [],
            "warnings": warnings,
            "rule_count": len(parsed),
            "rules": [r.to_dict() for r in parsed],
        }

    def reload_if_changed(self) -> None:
        """Safely reload /config/sources.yaml whenever the file is created or edited."""
        if not self.sources_yaml_path.exists():
            self._rules = []
            self._last_mtime = -1.0
            return

        mtime = self.sources_yaml_path.stat().st_mtime
        if mtime == self._last_mtime:
            return

        raw_text = self.sources_yaml_path.read_text(encoding="utf-8")
        parsed, _, _ = parse_and_validate_sources_yaml(raw_text)
        self._rules = parsed
        self._last_mtime = mtime

    async def classify(self, item: ClassificationInput) -> ClassificationResult | None:
        self.reload_if_changed()

        active_rules = [
            r
            for r in self._rules
            if r.slug not in AGGREGATOR_SOURCE_SLUGS and not is_aggregator_source_name(r.name)
        ]

        # Pass 0: Explicit original studio / publication / credit metadata (e.g. Stash studio, Babepedia gallery source)
        if item.extra_metadata:
            for meta_key, default_cat in (
                ("studio", "studio"),
                ("studio_name", "studio"),
                ("origin_source", "publication"),
                ("magazine", "publication"),
                ("publisher", "publication"),
            ):
                raw_origin = item.extra_metadata.get(meta_key)
                clean_origin = _clean_explicit_origin_source(
                    raw_origin if isinstance(raw_origin, str) else None
                )
                if not clean_origin:
                    continue
                canonical_name, canonical_cat = self.resolve_canonical_source(clean_origin)
                if canonical_name:
                    effective_cat = default_cat if canonical_name == clean_origin else canonical_cat
                    slug = re.sub(r"[^a-z0-9]+", "-", canonical_name.lower()).strip("-") or "source"
                    return ClassificationResult(
                        source_slug=slug,
                        source_name=canonical_name,
                        source_category=effective_cat,
                        stage=self.stage_name,
                        confidence=0.96,
                        matched_rule=slug,
                        matched_reason=f"Explicit {meta_key} metadata '{clean_origin}'",
                        clean_filename=build_clean_filename(item.filename, canonical_name),
                    )

        host = _extract_host(item.source_url)

        # Pass 1: Explicit first-party URL domain match (skip aggregator/mirror hosts like Reddit & Babepedia)
        if host and not is_aggregator_host(host):
            for rule in active_rules:
                for domain in rule.domains:
                    if _host_matches(host, domain):
                        return ClassificationResult(
                            source_slug=rule.slug,
                            source_name=rule.name,
                            source_category=rule.category,
                            stage=self.stage_name,
                            confidence=0.98,
                            matched_rule=rule.slug,
                            matched_reason=f"URL domain matched '{domain}'",
                            clean_filename=build_clean_filename(item.filename, rule.name),
                        )

        searchable_parts = [
            item.filename or "",
            item.title or "",
            item.description or "",
            " ".join(item.tags or []),
        ]
        if item.extra_metadata:
            for key in (
                "album",
                "gallery_title",
                "gallery_folder",
                "magazine",
                "publisher",
                "studio",
                "studio_name",
                "origin_source",
                "site",
            ):
                val = item.extra_metadata.get(key)
                if isinstance(val, str) and val.strip() and not is_aggregator_source_name(val):
                    searchable_parts.append(val.strip())
            # Include webpage_url only when it points to a first-party non-aggregator domain
            wp = item.extra_metadata.get("webpage_url")
            if isinstance(wp, str) and wp.strip() and not is_aggregator_host(_extract_host(wp)):
                searchable_parts.append(wp.strip())

        haystack = " | ".join(part for part in searchable_parts if part)
        haystack_lower = haystack.lower()

        # Pass 2: Compiled regex patterns against title, filename, album, and origin metadata
        for rule in active_rules:
            for pattern in rule.compiled_patterns:
                match = pattern.search(haystack)
                if match:
                    return ClassificationResult(
                        source_slug=rule.slug,
                        source_name=rule.name,
                        source_category=rule.category,
                        stage=self.stage_name,
                        confidence=0.92,
                        matched_rule=rule.slug,
                        matched_reason=f"Regex matched '{match.group(0)}'",
                        clean_filename=build_clean_filename(item.filename, rule.name),
                    )

        # Pass 3: Keyword matches
        for rule in active_rules:
            for keyword in rule.keywords:
                if keyword and keyword in haystack_lower:
                    return ClassificationResult(
                        source_slug=rule.slug,
                        source_name=rule.name,
                        source_category=rule.category,
                        stage=self.stage_name,
                        confidence=0.85,
                        matched_rule=rule.slug,
                        matched_reason=f"Keyword matched '{keyword}'",
                        clean_filename=build_clean_filename(item.filename, rule.name),
                    )

        return None

