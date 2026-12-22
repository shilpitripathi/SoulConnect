"""Loading and validation for the SoulConnect wisdom knowledge corpus."""

import json
from pathlib import Path

from pydantic import ValidationError as PydanticValidationError

from app.knowledge.schemas import KnowledgeDomain, WisdomEntry

DEFAULT_CORPUS_DIR = Path(__file__).parent / "corpus"


class CorpusValidationError(ValueError):
    """Raised when a knowledge corpus file is missing, malformed, or invalid."""


def load_corpus(corpus_dir: Path | None = None) -> list[WisdomEntry]:
    """Load and validate all JSON knowledge files from `corpus_dir`."""
    directory = corpus_dir if corpus_dir is not None else DEFAULT_CORPUS_DIR
    if not directory.exists() or not directory.is_dir():
        raise CorpusValidationError(f"Knowledge corpus directory not found: {directory}")

    json_files = sorted(directory.glob("*.json"))
    if not json_files:
        raise CorpusValidationError(f"No knowledge corpus JSON files found in: {directory}")

    entries: list[WisdomEntry] = []
    seen_ids: set[str] = set()

    for path in json_files:
        try:
            raw_data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise CorpusValidationError(
                f"Invalid JSON in corpus file '{path.name}': {exc}"
            ) from exc

        if not isinstance(raw_data, list):
            raise CorpusValidationError(
                f"Corpus file '{path.name}' must contain a JSON array."
            )

        for idx, item in enumerate(raw_data):
            if not isinstance(item, dict):
                raise CorpusValidationError(
                    f"Entry {idx} in '{path.name}' must be a JSON object."
                )
            try:
                entry = WisdomEntry.model_validate(item)
            except PydanticValidationError as exc:
                raise CorpusValidationError(
                    f"Invalid entry {idx} in '{path.name}': {exc}"
                ) from exc

            if entry.entry_id in seen_ids:
                raise CorpusValidationError(
                    f"Duplicate entry_id '{entry.entry_id}' found in '{path.name}'."
                )
            seen_ids.add(entry.entry_id)
            entries.append(entry)

    return entries


def get_available_domains(entries: list[WisdomEntry]) -> set[KnowledgeDomain]:
    """Return the set of domains represented in `entries`."""
    return {entry.domain for entry in entries}
