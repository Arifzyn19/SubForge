from __future__ import annotations

import json
from pathlib import Path

import pytest

from subforge.context.glossary import Glossary, GlossaryTerm, load_glossary
from subforge.domain.errors import ConfigError


def test_glossary_matching_casefold_and_case_sensitive() -> None:
    glossary = Glossary(
        terms=[
            GlossaryTerm(source_term="senpai", target_term="senpai"),
            GlossaryTerm(source_term="ID", target_term="Ida", case_sensitive=True),
        ]
    )
    assert glossary.matches("SENPAI and ID") == {"senpai": "senpai", "ID": "Ida"}


def test_load_json_glossary(tmp_path: Path) -> None:
    path = tmp_path / "glossary.json"
    path.write_text(json.dumps({"terms": [{"source_term": "先輩", "target_term": "senpai"}]}), encoding="utf-8")
    assert load_glossary(path).matches("先輩、おはよう") == {"先輩": "senpai"}


def test_language_pair_glossary_schema(tmp_path: Path) -> None:
    path = tmp_path / "ja-id.json"
    path.write_text(
        json.dumps(
            {
                "language_pair": "ja-id",
                "entries": [
                    {"source": "先生", "translation": "Guru", "notes": "keep"}
                ],
            }
        ),
        encoding="utf-8",
    )
    glossary = load_glossary(path)
    assert glossary.language_pair == "ja-id"
    assert glossary.matches("先生") == {"先生": "Guru"}


def test_pair_glossary_mismatch_is_ignored(tmp_path: Path) -> None:
    path = tmp_path / "ja-id.json"
    path.write_text(
        json.dumps(
            {
                "language_pair": "ja-id",
                "entries": [{"source": "先生", "translation": "Guru"}],
            }
        ),
        encoding="utf-8",
    )
    assert load_glossary(path, language_pair="ja-en").terms == []


def test_load_csv_glossary(tmp_path: Path) -> None:
    path = tmp_path / "glossary.csv"
    path.write_text("source_term,target_term\n先輩,senpai\n", encoding="utf-8")
    assert load_glossary(path).matches("先輩") == {"先輩": "senpai"}


def test_invalid_glossary_is_config_error(tmp_path: Path) -> None:
    path = tmp_path / "bad.json"
    path.write_text("{bad", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_glossary(path)
