"""
services/audit/terminal_logger.py
=================================
Enterprise-Grade Clean Terminal Logging for Dhatu Bodh (Spectral Lab - MaterialID).
Provides:
  - Windows VT100 ANSI escape sequence activation
  - ColoredFormatter for Python/Django standard logging (`django.server`, `django.request`, `dhatu_bodh`)
  - ColoredRequestLoggingMiddleware for HTTP request/response timing
  - Clean, professional formatting without garish neon background blocks or noisy banners
"""

import logging
import os
import sys
import time
from datetime import datetime
from typing import Any, Dict, Optional


def _enable_windows_ansi() -> None:
    """Enable native ANSI escape sequences in Windows PowerShell / CMD consoles."""
    if sys.platform == "win32":
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            # STD_OUTPUT_HANDLE = -11, STD_ERROR_HANDLE = -12
            # ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004
            for handle_id in (-11, -12):
                handle = kernel32.GetStdHandle(handle_id)
                mode = ctypes.c_ulong()
                if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                    kernel32.SetConsoleMode(handle, mode.value | 0x0004)
        except Exception:
            pass


_enable_windows_ansi()


class ANSI:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"

    # Subtle standard foreground colors (clean, professional enterprise palette)
    CYAN = "\033[36m"
    BLUE = "\033[34m"
    GREEN = "\033[32m"
    YELLOW = "\033[33m"
    RED = "\033[31m"
    MAGENTA = "\033[35m"
    WHITE = "\033[37m"
    GRAY = "\033[90m"

    # Background badges disabled to maintain a clean, professional terminal
    BG_BLUE = ""
    BG_GREEN = ""
    BG_YELLOW = ""
    BG_RED = ""
    BG_MAGENTA = ""
    BG_CYAN = ""


LEVEL_COLORS = {
    "DEBUG": ANSI.GRAY,
    "INFO": ANSI.CYAN,
    "WARNING": ANSI.YELLOW,
    "WARN": ANSI.YELLOW,
    "ERROR": ANSI.RED,
    "CRITICAL": ANSI.RED,
}

LEVEL_NAMES = {
    "DEBUG": "DEBUG",
    "INFO": "INFO ",
    "WARNING": "WARN ",
    "WARN": "WARN ",
    "ERROR": "ERROR",
    "CRITICAL": "CRIT ",
}


def _status_color(status_code: int) -> str:
    if 200 <= status_code < 300:
        return ANSI.GREEN
    if 300 <= status_code < 400:
        return ANSI.CYAN
    if 400 <= status_code < 500:
        return ANSI.YELLOW
    return ANSI.RED


class ColoredFormatter(logging.Formatter):
    """
    Clean, professional terminal logging formatter for Django runserver.
    Formats logs with standard timestamps, aligned level indicators,
    muted logger names, and subtle status code highlighting.
    """

    def format(self, record: logging.LogRecord) -> str:
        ts = datetime.fromtimestamp(record.created).strftime("%Y-%m-%d %H:%M:%S")
        level_raw = record.levelname
        lvl_display = LEVEL_NAMES.get(level_raw, f"{level_raw:<5}")
        lvl_color = LEVEL_COLORS.get(level_raw, ANSI.WHITE)
        msg = record.getMessage()

        # Clean status code highlighting for django.server access logs
        if record.name == "django.server":
            status_code = getattr(record, "status_code", None)
            if status_code:
                try:
                    sc = int(status_code)
                    sc_col = _status_color(sc)
                    sc_str = f" {sc} "
                    if sc_str in msg:
                        msg = msg.replace(sc_str, f" {sc_col}{sc}{ANSI.RESET} ", 1)
                except Exception:
                    pass
            else:
                for sc in (200, 201, 204, 301, 302, 304, 400, 401, 403, 404, 405, 500, 502, 503):
                    sc_str = f" {sc} "
                    if sc_str in msg:
                        sc_col = _status_color(sc)
                        msg = msg.replace(sc_str, f" {sc_col}{sc}{ANSI.RESET} ", 1)
                        break

        prefix = (
            f"{ANSI.GRAY}[{ts}]{ANSI.RESET} "
            f"[{lvl_color}{lvl_display}{ANSI.RESET}] "
            f"{ANSI.GRAY}[{record.name}]{ANSI.RESET}"
        )

        formatted = f"{prefix} {msg}"
        if record.exc_info:
            exc_text = self.formatException(record.exc_info)
            formatted += f"\n{ANSI.RED}{exc_text}{ANSI.RESET}"
        return formatted


def get_terminal_logger(name: str = "dhatu_bodh") -> logging.Logger:
    return logging.getLogger(name)


def log_prediction_summary(*args: Any, **kwargs: Any) -> None:
    """No-op: Removed noisy terminal prediction banner per user request."""
    pass


def log_kb_customization(
    target_type: str,
    identifier: str,
    summary: str,
) -> None:
    """Log knowledge base customization cleanly."""
    logger = get_terminal_logger("dhatu_bodh.kb")
    logger.info(f"KB Customized: [{target_type}] {identifier} - {summary}")


class ColoredRequestLoggingMiddleware:
    """
    Middleware that records HTTP request execution time.
    Logs at DEBUG level to avoid duplicating django.server request lines during runserver.
    """

    def __init__(self, get_response):
        self.get_response = get_response
        self.logger = get_terminal_logger("dhatu_bodh.http")

    def __call__(self, request):
        t0 = time.perf_counter()
        response = self.get_response(request)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        path = request.get_full_path()
        status_code = getattr(response, "status_code", 200)

        # Skip routine static assets
        if path.startswith("/static/") and status_code < 400:
            return response

        method = request.method.upper()
        self.logger.debug(
            f"{method:<6} {path:<40} {status_code} ({elapsed_ms:.1f}ms)"
        )
        return response
