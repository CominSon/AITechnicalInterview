"""Какие языки редактора поддерживают кнопку «Запустить»."""
from __future__ import annotations

# editor_language (monaco) → режим runner
RUNNABLE_EDITOR_LANGUAGES = frozenset({"python", "sql"})

# Навыки в админке, для которых показываем пометку о прогоне
RUNNABLE_ADMIN_SKILLS = frozenset({"Python", "SQL"})


def normalize_editor_language(language: str | None) -> str:
    return (language or "").strip().lower()


def is_runnable_editor_language(language: str | None) -> bool:
    return normalize_editor_language(language) in RUNNABLE_EDITOR_LANGUAGES


def runner_kind_for_language(language: str | None) -> str | None:
    lang = normalize_editor_language(language)
    if lang == "python":
        return "python"
    if lang == "sql":
        return "sql"
    return None
