from __future__ import annotations

import csv
import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from subforge.domain.errors import ConfigError


class GlossaryTerm(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_term: str = Field(min_length=1)
    target_term: str = Field(min_length=1)
    notes: str | None = None
    case_sensitive: bool = False


class Glossary(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    terms: list[GlossaryTerm] = Field(default_factory=list)
    language_pair: str | None = None

    def matches(self, text: str) -> dict[str, str]:
        result: dict[str, str] = {}
        lowered = text.casefold()
        for term in self.terms:
            found = (
                term.source_term in text
                if term.case_sensitive
                else term.source_term.casefold() in lowered
            )
            if found:
                result[term.source_term] = term.target_term
        return result


def load_glossary(path: Path, *, language_pair: str | None = None) -> Glossary:
    path = path.expanduser().resolve()
    if not path.is_file():
        raise ConfigError(f"Glossary file not found: {path}")
    try:
        if path.suffix.lower() == ".json":
            data = json.loads(path.read_text(encoding="utf-8"))
        elif path.suffix.lower() == ".csv":
            with path.open(newline="", encoding="utf-8-sig") as f:
                data = {"terms": list(csv.DictReader(f))}
        else:
            raise ConfigError("Glossary format must be .json or .csv")
        if isinstance(data, list):
            data = {"terms": data}
        if isinstance(data, dict) and "entries" in data:
            entries = data["entries"]
            if not isinstance(entries, list) or any(
                not isinstance(entry, dict) for entry in entries
            ):
                raise ConfigError("Glossary 'entries' must be a list of objects")
            data = {
                "language_pair": data.get("language_pair"),
                "terms": [
                    {
                        "source_term": entry.get("source"),
                        "target_term": entry.get("translation"),
                        "notes": entry.get("notes"),
                        "case_sensitive": entry.get("case_sensitive", False),
                    }
                    for entry in data["entries"]
                ],
            }
        glossary = Glossary.model_validate(data)
        if (
            glossary.language_pair is not None
            and language_pair is not None
            and glossary.language_pair != language_pair
        ):
            return Glossary()
        return glossary
    except (OSError, json.JSONDecodeError, ValidationError) as e:
        raise ConfigError(f"Invalid glossary file '{path.name}': {e}") from e
