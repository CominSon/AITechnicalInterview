"""Запуск SQL в схеме PostgreSQL на всё интервью (CREATE/INSERT сохраняются между Run)."""
from __future__ import annotations

import logging
import re
from urllib.parse import urlparse, urlunparse
from uuid import UUID

logger = logging.getLogger(__name__)

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _to_psycopg_url(database_url: str) -> str:
    """postgresql+asyncpg://… → postgresql://…"""
    url = database_url.strip()
    if url.startswith("postgresql+asyncpg://"):
        return "postgresql://" + url[len("postgresql+asyncpg://") :]
    if url.startswith("postgres+asyncpg://"):
        return "postgresql://" + url[len("postgres+asyncpg://") :]
    if url.startswith("postgresql+psycopg://"):
        return "postgresql://" + url[len("postgresql+psycopg://") :]
    return url


def schema_for_interview(interview_id: UUID) -> str:
    # стабильное имя на всю сессию интервью
    name = f"iv_{interview_id.hex[:24]}"
    if not _IDENT_RE.match(name):
        raise ValueError("bad schema name")
    return name


def _split_statements(script: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    in_single = False
    in_double = False
    i = 0
    while i < len(script):
        ch = script[i]
        if ch == "'" and not in_double:
            in_single = not in_single
            buf.append(ch)
        elif ch == '"' and not in_single:
            in_double = not in_double
            buf.append(ch)
        elif ch == ";" and not in_single and not in_double:
            stmt = "".join(buf).strip()
            if stmt:
                parts.append(stmt)
            buf = []
        else:
            buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _schema_approx_bytes(cur, schema: str) -> int:
    cur.execute(
        """
        SELECT COALESCE(SUM(pg_total_relation_size(c.oid)), 0)::bigint
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = %s AND c.relkind IN ('r', 'i', 'm', 't')
        """,
        (schema,),
    )
    row = cur.fetchone()
    if not row:
        return 0
    if isinstance(row, dict):
        return int(next(iter(row.values())) or 0)
    return int(row[0] or 0)


def drop_interview_sql_schema(interview_id: UUID, *, database_url: str) -> None:
    """Удалить схему интервью после завершения (освободить место)."""
    try:
        import psycopg
    except ImportError:
        return
    url = _to_psycopg_url(database_url)
    parsed = urlparse(url)
    if parsed.scheme not in ("postgresql", "postgres"):
        return
    schema = schema_for_interview(interview_id)
    try:
        with psycopg.connect(urlunparse(parsed), connect_timeout=10) as conn:
            conn.autocommit = True
            with conn.cursor() as cur:
                cur.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        logger.info("code_runner schema dropped interview=%s schema=%s", interview_id, schema)
    except Exception:
        logger.exception("code_runner schema drop failed interview=%s", interview_id)


def run_sql_script(
    code: str,
    *,
    database_url: str,
    timeout_sec: float,
    interview_id: UUID,
    max_schema_mb: float = 32.0,
) -> dict:
    try:
        import psycopg
        from psycopg.rows import dict_row
    except ImportError:
        return {
            "ok": False,
            "stdout": "",
            "stderr": "Пакет psycopg не установлен. Добавьте psycopg[binary] в окружение.",
            "error_code": "psycopg_missing",
            "tables": [],
        }

    url = _to_psycopg_url(database_url)
    parsed = urlparse(url)
    if parsed.scheme not in ("postgresql", "postgres"):
        return {
            "ok": False,
            "stdout": "",
            "stderr": "Для SQL нужен PostgreSQL (CODE_RUNNER_DATABASE_URL).",
            "error_code": "sql_unavailable",
            "tables": [],
        }

    try:
        schema = schema_for_interview(interview_id)
    except ValueError:
        return {
            "ok": False,
            "stdout": "",
            "stderr": "Некорректное имя схемы.",
            "error_code": "internal",
            "tables": [],
        }

    statements = _split_statements(code)
    if not statements:
        return {
            "ok": False,
            "stdout": "",
            "stderr": "Пустой SQL-скрипт.",
            "error_code": "empty",
            "tables": [],
        }

    tables: list[dict] = []
    logs: list[str] = []
    connect_url = urlunparse(parsed)
    max_bytes = int(max(1.0, max_schema_mb) * 1024 * 1024)

    try:
        with psycopg.connect(connect_url, connect_timeout=min(10, int(timeout_sec))) as conn:
            conn.autocommit = True
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
                cur.execute(f"SET search_path TO {schema}, public")
                timeout_ms = max(1000, int(timeout_sec * 1000))
                cur.execute(f"SET statement_timeout = {timeout_ms}")

                size_before = _schema_approx_bytes(cur, schema)
                if size_before > max_bytes:
                    return {
                        "ok": False,
                        "stdout": "",
                        "stderr": (
                            f"Лимит данных сессии исчерпан (~{max_schema_mb:.0f} МБ). "
                            "Удалите лишние таблицы (DROP TABLE …) или продолжите без новых INSERT."
                        ),
                        "error_code": "schema_quota",
                        "tables": [],
                        "session_note": f"Схема сессии: {schema}",
                    }

                for stmt in statements:
                    cur.execute(stmt)
                    if cur.description:
                        rows = cur.fetchmany(100)
                        cols = [d.name for d in cur.description]
                        tables.append(
                            {
                                "columns": cols,
                                "rows": [[row.get(c) for c in cols] for row in rows],
                                "row_count": len(rows),
                                "truncated": cur.rowcount is not None and cur.rowcount > len(rows),
                            }
                        )
                        logs.append(f"OK SELECT/RETURNING → {len(rows)} строк(и)")
                    else:
                        rc = cur.rowcount if cur.rowcount is not None else 0
                        logs.append(f"OK ({rc} row(s) affected)")

                size_after = _schema_approx_bytes(cur, schema)
                if size_after > max_bytes:
                    logs.append(
                        f"Предупреждение: размер данных сессии ~{size_after / (1024 * 1024):.1f} МБ "
                        f"(лимит {max_schema_mb:.0f} МБ)."
                    )
    except Exception as exc:
        msg = str(exc)
        if "statement timeout" in msg.lower() or "canceling statement" in msg.lower():
            return {
                "ok": False,
                "stdout": "\n".join(logs),
                "stderr": f"Превышено время выполнения SQL ({timeout_sec:.0f} с).",
                "error_code": "timeout",
                "tables": tables,
                "session_note": f"Схема сессии сохранена: {schema}",
            }
        return {
            "ok": False,
            "stdout": "\n".join(logs),
            "stderr": msg[:4000],
            "error_code": "sql_error",
            "tables": tables,
            "session_note": f"Схема сессии сохранена: {schema}",
        }

    return {
        "ok": True,
        "stdout": "\n".join(logs),
        "stderr": "",
        "error_code": None,
        "tables": tables,
        "session_note": (
            f"Данные сохранены в схеме сессии до конца интервью ({schema}). "
            "Следующий Run увидит созданные таблицы."
        ),
    }
