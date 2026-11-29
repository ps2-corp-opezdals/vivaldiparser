"""
chrome_time.py — общий пересчёт Chromium-времени для модулей Vivaldi*.

Chromium хранит время как МИКРОсекунды с 1601-01-01 UTC.
FILETIME (его принимает каркасный TimeConverter) — 100-нс интервалы с той же эпохи,
поэтому перевод: filetime = chromium_microseconds * 10.
"""
from datetime import datetime, timezone
from typing import Optional

from Common.Routines import TimeConverter

FILETIME_EPOCH = datetime(1601, 1, 1, tzinfo=timezone.utc)


def chromium_to_filetime(microseconds: int) -> int:
    """Перевести Chromium-время (мкс с 1601-01-01 UTC) в FILETIME."""
    return int(microseconds) * 10


def chromium_to_datetime(microseconds: Optional[int], tz=timezone.utc) -> Optional[datetime]:
    """
    Перевести Chromium-время в aware-datetime в заданной таймзоне.

    Для отсутствующего, нулевого или некорректного значения возвращается None:
    модуль должен записать пустое поле DateTime_*, а не фантомную дату 1970 года.

    Returns:
        Optional[datetime]: aware-datetime либо None, если времени нет
    """
    if microseconds is None:
        return None

    try:
        value = int(microseconds)
    except (TypeError, ValueError, OverflowError):
        return None

    if value <= 0:
        return None

    filetime = chromium_to_filetime(value)
    try:
        dt = TimeConverter.FILETIMEToDatetime(filetime)
    except (OSError, OverflowError, ValueError):
        return None

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(tz)


def format_datetime(dt: Optional[datetime]) -> str:
    """Строка времени в едином формате для полей БД (ISO 8601 с пробелом)."""
    if dt is None:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat(sep=" ")
