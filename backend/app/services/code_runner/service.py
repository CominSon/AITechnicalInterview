"""Оркестрация запуска кода из редактора интервью."""
from __future__ import annotations

import asyncio
import logging
import time
from collections import defaultdict
from dataclasses import dataclass
from uuid import UUID

from app.config import get_settings
from app.services.code_runner.capabilities import (
    is_runnable_editor_language,
    runner_kind_for_language,
)
from app.services.code_runner.python_exec import run_python_code
from app.services.code_runner.sql_exec import drop_interview_sql_schema, run_sql_script

logger = logging.getLogger(__name__)

_last_run_at: dict[str, float] = defaultdict(float)
_run_counts: dict[str, int] = defaultdict(int)


@dataclass
class RunResult:
    ok: bool
    language: str
    kind: str
    stdout: str
    stderr: str
    duration_ms: int
    error_code: str | None = None
    tables: list[dict] | None = None
    exit_code: int | None = None
    dialect_note: str | None = None
    session_note: str | None = None


def code_runner_sql_url() -> str | None:
    settings = get_settings()
    explicit = (getattr(settings, "code_runner_database_url", "") or "").strip()
    if explicit:
        return explicit
    db = (settings.database_url or "").strip()
    if db.startswith("postgresql") or db.startswith("postgres"):
        # отдельная БД на том же инстансе, если указан путь без /code_runner
        return db.replace("+asyncpg", "").replace("+psycopg", "")
    return None


def capabilities_payload(editor_language: str | None, sql_dialect: str | None = None) -> dict:
    settings = get_settings()
    enabled = bool(getattr(settings, "code_runner_enabled", True))
    lang = (editor_language or "").strip().lower()
    runnable = enabled and is_runnable_editor_language(lang)
    sql_url = code_runner_sql_url()
    return {
        "enabled": enabled,
        "runnable": runnable,
        "language": lang or None,
        "supported_languages": sorted(["python", "sql"]),
        "sql_available": bool(sql_url),
        "python_available": True,
        "sql_dialect": sql_dialect,
        "note": (
            "Доступен прогон Python и SQL (PostgreSQL). "
            "SQL-объекты живут в рамках одного интервью (до завершения), затем удаляются. "
            "Greenplum и другие диалекты — в эмуляции PostgreSQL."
            if runnable
            else "Для текущего языка редактора запуск кода недоступен."
        ),
    }


def cleanup_interview_code_runner(interview_id: UUID) -> None:
    """Снести SQL-схему интервью после complete (или вручную)."""
    sql_url = code_runner_sql_url()
    if not sql_url:
        return
    drop_interview_sql_schema(interview_id, database_url=sql_url)


async def execute_editor_code(
    *,
    interview_id: UUID,
    language: str,
    code: str,
    sql_dialect: str | None = None,
) -> RunResult:
    settings = get_settings()
    if not getattr(settings, "code_runner_enabled", True):
        return RunResult(
            ok=False,
            language=language,
            kind="none",
            stdout="",
            stderr="Запуск кода отключён (CODE_RUNNER_ENABLED=false).",
            duration_ms=0,
            error_code="disabled",
        )

    kind = runner_kind_for_language(language)
    if not kind:
        return RunResult(
            ok=False,
            language=language,
            kind="none",
            stdout="",
            stderr="Для этого языка запуск не поддерживается. Доступны Python и SQL.",
            duration_ms=0,
            error_code="unsupported_language",
        )

    text = code or ""
    max_chars = int(getattr(settings, "code_runner_max_code_chars", 50_000) or 50_000)
    if not text.strip():
        return RunResult(
            ok=False,
            language=language,
            kind=kind,
            stdout="",
            stderr="Редактор пуст — нечего запускать.",
            duration_ms=0,
            error_code="empty",
        )
    if len(text) > max_chars:
        return RunResult(
            ok=False,
            language=language,
            kind=kind,
            stdout="",
            stderr=f"Слишком длинный код (лимит {max_chars} символов).",
            duration_ms=0,
            error_code="too_large",
        )

    key = str(interview_id)
    now = time.monotonic()
    cooldown = float(getattr(settings, "code_runner_cooldown_sec", 3.0) or 3.0)
    last = _last_run_at[key]
    if now - last < cooldown:
        wait = cooldown - (now - last)
        return RunResult(
            ok=False,
            language=language,
            kind=kind,
            stdout="",
            stderr=f"Подождите {wait:.1f} с перед следующим запуском.",
            duration_ms=0,
            error_code="rate_limited",
        )
    max_runs = int(getattr(settings, "code_runner_max_runs_per_interview", 80) or 80)
    if _run_counts[key] >= max_runs:
        return RunResult(
            ok=False,
            language=language,
            kind=kind,
            stdout="",
            stderr=f"Достигнут лимит запусков за интервью ({max_runs}).",
            duration_ms=0,
            error_code="run_limit",
        )

    _last_run_at[key] = now
    _run_counts[key] += 1
    timeout = float(getattr(settings, "code_runner_timeout_sec", 8.0) or 8.0)
    t0 = time.perf_counter()

    dialect_note = None
    if kind == "sql":
        dialect_note = (
            "SQL-сессия одна на всё интервью: CREATE/INSERT сохраняются между запусками "
            "и удаляются после завершения интервью."
        )
        if sql_dialect and sql_dialect not in ("PostgreSQL", "ANSI SQL", ""):
            dialect_note += (
                f" Диалект вакансии: {sql_dialect} (выполнение в PostgreSQL)."
            )

    if kind == "python":
        raw = await asyncio.to_thread(
            run_python_code,
            text,
            timeout_sec=timeout,
            python_bin=getattr(settings, "code_runner_python_bin", "") or None,
        )
    else:
        sql_url = code_runner_sql_url()
        if not sql_url:
            return RunResult(
                ok=False,
                language=language,
                kind=kind,
                stdout="",
                stderr=(
                    "SQL-runner недоступен: задайте CODE_RUNNER_DATABASE_URL "
                    "(PostgreSQL), например postgresql://interview:interview@127.0.0.1:5432/code_runner"
                ),
                duration_ms=int((time.perf_counter() - t0) * 1000),
                error_code="sql_unavailable",
                dialect_note=dialect_note,
            )
        max_schema_mb = float(getattr(settings, "code_runner_max_schema_mb", 32.0) or 32.0)
        raw = await asyncio.to_thread(
            run_sql_script,
            text,
            database_url=sql_url,
            timeout_sec=timeout,
            interview_id=interview_id,
            max_schema_mb=max_schema_mb,
        )

    duration_ms = int((time.perf_counter() - t0) * 1000)
    logger.info(
        "code_run interview=%s kind=%s ok=%s ms=%s err=%s",
        interview_id,
        kind,
        raw.get("ok"),
        duration_ms,
        raw.get("error_code"),
    )
    session_note = raw.get("session_note")
    note = dialect_note
    if session_note:
        note = f"{dialect_note} {session_note}".strip() if dialect_note else str(session_note)

    return RunResult(
        ok=bool(raw.get("ok")),
        language=language,
        kind=kind,
        stdout=str(raw.get("stdout") or ""),
        stderr=str(raw.get("stderr") or ""),
        duration_ms=duration_ms,
        error_code=raw.get("error_code"),
        tables=raw.get("tables") if isinstance(raw.get("tables"), list) else None,
        exit_code=raw.get("exit_code"),
        dialect_note=note,
        session_note=str(session_note) if session_note else None,
    )
