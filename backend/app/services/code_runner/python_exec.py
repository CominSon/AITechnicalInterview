"""Запуск Python-кода кандидата в ограниченном subprocess."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path


def run_python_code(code: str, *, timeout_sec: float, python_bin: str | None = None) -> dict:
    bin_path = (python_bin or sys.executable or "python3").strip() or "python3"
    with tempfile.TemporaryDirectory(prefix="interview_py_") as tmp:
        script = Path(tmp) / "main.py"
        script.write_text(code, encoding="utf-8")
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": tmp,
            "LANG": os.environ.get("LANG", "C.UTF-8"),
            "PYTHONIOENCODING": "utf-8",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        try:
            proc = subprocess.run(
                [bin_path, "-I", str(script)],
                cwd=tmp,
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout_sec,
            )
        except subprocess.TimeoutExpired:
            return {
                "ok": False,
                "stdout": "",
                "stderr": f"Превышено время выполнения ({timeout_sec:.0f} с).",
                "error_code": "timeout",
            }
        except FileNotFoundError:
            return {
                "ok": False,
                "stdout": "",
                "stderr": f"Интерпретатор Python не найден: {bin_path}",
                "error_code": "python_missing",
            }
        except OSError as exc:
            return {
                "ok": False,
                "stdout": "",
                "stderr": f"Не удалось запустить Python: {exc}",
                "error_code": "spawn_failed",
            }

        stdout = (proc.stdout or "")[-20_000:]
        stderr = (proc.stderr or "")[-20_000:]
        ok = proc.returncode == 0
        return {
            "ok": ok,
            "stdout": stdout,
            "stderr": stderr,
            "exit_code": proc.returncode,
            "error_code": None if ok else "runtime_error",
        }
