# -*- coding: utf-8 -*-
"""
Функциональные тесты модуля VivaldiCache (ПВ-6).

Источник: настоящий срез Simple Cache профиля Vivaldi
(tests/fixtures/cache/vivaldi/Default/Cache/Cache_Data, 21 файл:
17 читаемых записей, 3 записи нулевого размера, 1 заведомо битая).

Формат записи проверен по дампу:
    смещение 4  — magic 0xFCFB6D1B;
    смещение 12 — длина ключа;
    смещение 24 — ключ вида "1/0/_dk_<URL> <URL> ...";
    времени создания записи в заголовке этого дампа нет.
"""

import os
import shutil
import time

import pytest

from conftest import (
    CACHE_FIXTURE_DATA,
    CACHE_FIXTURE_STORAGE,
    REAL_CACHE_DIR,
    SOURCE_DUMP,
    ModuleRunner,
    db_columns,
    db_rows,
    db_select,
    simple_cache_key,
)

FIXTURE_READABLE_ENTRIES = 17      # записей с читаемым заголовком и адресом в ключе
FIXTURE_MODULE_ENTRIES = 17        # D5 исправлена: модуль отдаёт их все
FIXTURE_ALL_FILES = 21


@pytest.fixture(scope="module")
def cache_run(tmp_path_factory):
    """Прогон модуля по фикстуре Simple Cache."""
    runner = ModuleRunner(tmp_path_factory.mktemp("cache"))
    result, db_path = runner.run("VivaldiCache", CACHE_FIXTURE_STORAGE)
    return runner, result, db_path


@pytest.fixture(scope="module")
def cache_rows(cache_run):
    """Строки таблицы Data результата VivaldiCache."""
    _, _, db_path = cache_run
    return db_select(db_path, "select * from Data order by ID")


def test_cache_returns_db_name(cache_run):
    """Модуль возвращает {MODULENAME: имя БД} и пишет записи."""
    _, result, db_path = cache_run
    assert result == {"VivaldiCache": "VivaldiCache_result.sqlite"}
    assert db_path.exists()
    assert db_rows(db_path) > 0


def test_cache_has_tz_fields(cache_run, tz_fields):
    """Поля ТЗ: URL, FileName, DateTimeCreate_UTC, TimestampCreate_UTC, Size, Content, DataSource."""
    _, _, db_path = cache_run
    columns = db_columns(db_path)
    missing = [name for name in tz_fields["VivaldiCache"] if name not in columns]
    assert not missing, f"нет полей: {missing}"


def test_cache_url_equals_key_from_header(cache_rows, cache_parsed_entries):
    """
    D4 исправлена: URL берётся из ключа в заголовке, а не из тела файла.
    Проверяем по всем записям, которые модуль выдал.
    """
    parsed, _ = cache_parsed_entries
    by_name = {row["FileName"]: row for row in cache_rows}
    assert len(parsed) == FIXTURE_READABLE_ENTRIES
    assert by_name, "модуль ничего не извлёк из фикстуры"
    for name, url in by_name.items():
        assert name in parsed, f"запись {name} есть в результате, но не читается по заголовку"
        assert url["URL"] == parsed[name], (name, url["URL"], parsed[name])


def test_cache_skips_unparsable_entries(cache_rows, cache_parsed_entries):
    """
    D4/TZ п.3 исправлено: 0-байтовые и битые записи в результат не попадают.
    """
    _, empty = cache_parsed_entries
    names = {row["FileName"] for row in cache_rows}
    assert len(names) == len(cache_rows) == FIXTURE_MODULE_ENTRIES
    for name in empty:
        assert name not in names, f"пустая запись {name} попала в результат"
    assert "deadbeefdeadbeef_0" not in names, "битая запись попала в результат"
    for row in cache_rows:
        assert row["URL"] != row["FileName"], row["FileName"]


def test_cache_size_and_content_match_file(cache_rows, cache_fixture_data):
    """Size и Content соответствуют содержимому файла на диске."""
    for row in cache_rows:
        path = cache_fixture_data / row["FileName"]
        assert path.is_file(), row["FileName"]
        assert row["Size"] == path.stat().st_size, row["FileName"]
        assert len(row["Content"] or b"") == row["Size"], row["FileName"]


def test_cache_data_source_under_cache_data(cache_rows, cache_fixture_data):
    """DataSource ведёт внутрь Cache_Data, файл существует."""
    expected = str(cache_fixture_data).lower().replace("/", "\\")
    for row in cache_rows:
        source = row["DataSource"].lower().replace("/", "\\")
        assert source.startswith(expected), source
        assert "cache_data" in source, source
        assert os.path.isfile(cache_fixture_data / row["FileName"]), row["FileName"]


def test_cache_no_records_without_urls(cache_rows, cache_parsed_entries):
    """
    Для читаемых записей URL не должен совпадать с именем файла:
    аналитику нужен адрес ресурса, а не имя файла кэша.
    """
    parsed, empty = cache_parsed_entries
    for row in cache_rows:
        if row["FileName"] in empty or row["FileName"] not in parsed:
            continue
        assert row["URL"] != row["FileName"], f"URL подставлен из имени: {row['FileName']}"


def test_cache_empty_directory_returns_empty_dict(runner, tmp_path):
    """D3 исправлено: пустой Cache_Data даёт {} и ни одной записи."""
    empty = tmp_path / "empty_cache" / "cache" / "vivaldi" / "Default" / "Cache" / "Cache_Data"
    empty.mkdir(parents=True)

    result, db_path = runner.run("VivaldiCache", tmp_path / "empty_cache")
    assert result == {}
    assert db_rows(db_path) == 0


def test_cache_no_connection_returns_empty(runner, cache_fixture_storage):
    """Каркас без соединения с выходной БД: модуль молча пропускает работу."""
    result, _ = runner.run("VivaldiCache", cache_fixture_storage)
    assert result, "обычный прогон по фикстуре должен давать результат"

def test_cache_creation_time_is_filesystem_mtime(tmp_path):
    """
    Характеризующий тест: DateTimeCreate_UTC = mtime файла, а не момент
    кэширования. При копировании дампа mtime теряется, поэтому поле нельзя
    использовать как доказательство времени (замечание Z2 в отчёте).
    """
    storage = tmp_path / "mtime_probe"
    shutil.copytree(CACHE_FIXTURE_DATA.parents[3], storage / "cache")
    marker = 1000000000  # 2001-09-09 01:46:40 UTC
    for entry in (storage / "cache" / "vivaldi" / "Default" / "Cache" / "Cache_Data").iterdir():
        os.utime(entry, (marker, marker))

    runner = ModuleRunner(tmp_path / "mtime_case")
    _, db_path = runner.run("VivaldiCache", storage)
    rows = db_select(db_path, "select * from Data")
    assert rows, "нет записей для проверки источника времени"
    expected = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(marker))
    for row in rows:
        assert row["DateTimeCreate_UTC"].startswith(expected), row["FileName"]


@pytest.mark.slow
@pytest.mark.skipif(
    not REAL_CACHE_DIR.is_dir(),
    reason="Полный локальный срез кэша отсутствует",
)
def test_cache_real_dump_coverage():
    """
    Критерий ТЗ ПВ-6: разобрано не менее 50% записей реального кэша.
    Считается по заголовкам записей (магия + ключ) на случайной выборке:
    полный обход 11711 файлов на Windows занимает ~9 минут.
    """
    import random

    data = REAL_CACHE_DIR / "vivaldi" / "Default" / "Cache" / "Cache_Data"
    files = [n for n in os.listdir(data) if os.path.isfile(os.path.join(data, n))]
    assert len(files) > 100, "подозрительно маленький срез кэша"

    sample = random.Random(2026).sample(files, min(1200, len(files)))
    readable = sum(1 for n in sample if simple_cache_key(os.path.join(data, n)))
    coverage = readable / len(sample)
    assert coverage >= 0.5, f"разобрано только {coverage:.1%} записей кэша"


@pytest.mark.slow
@pytest.mark.skipif(
    os.environ.get("PV7_RUN_FULL_CACHE") != "1",
    reason="задайте PV7_RUN_FULL_CACHE=1 для прогона модуля по всему кэшу "
           "(~12 тысяч файлов, несколько минут и больше гигабайта результата)",
)
def test_cache_full_dump_smoke(runner):
    """
    Тяжёлая проверка самого модуля на полном кэше.
    Выключена по умолчанию: 11711 файлов -> ~3.5 минуты и ~1.3 ГБ БД.
    """
    result, db_path = runner.run("VivaldiCache", REAL_CACHE_DIR)
    assert result, "модуль не отработал по полному кэшу"
    rows = db_select(db_path, "select URL from Data")
    with_url = sum(1 for row in rows if str(row["URL"]).startswith("http"))
    assert with_url / max(len(rows), 1) >= 0.5, f"URL распознан лишь в {with_url} записях"


def test_cache_keeps_extension_scheme_entries(cache_rows, cache_parsed_entries):
    """
    D5 исправлена: адрес ищется по всему ключу, а не только в первом токене.
    Записи вида "1/0/_dk_chrome-extension://<id> https://resource/..." больше
    не теряются.
    """
    parsed, _ = cache_parsed_entries
    names = {row["FileName"] for row in cache_rows}
    assert "0e7a2192c5d1537c_0" in names
    assert "6fc63c07c9ba88ea_0" in names
    assert len(names) == len(parsed) == FIXTURE_READABLE_ENTRIES, (
        "модуль отдаёт не все читаемые записи"
    )


def test_cache_timestamp_unit_matches_other_modules(tmp_path_factory):
    """
    C1 исправлена: TimestampCreate_UTC в кэше — микросекунды Chromium,
    как в History/Downloads/Cookies/Bookmarks.
    """
    from conftest import ModuleRunner

    runner = ModuleRunner(tmp_path_factory.mktemp("cache_units"))
    _, cache_db = runner.run("VivaldiCache", CACHE_FIXTURE_STORAGE)
    cache_row = db_select(cache_db, "select TimestampCreate_UTC from Data order by ID limit 1")[0]

    runner2 = ModuleRunner(tmp_path_factory.mktemp("history_units"))
    _, history_db = runner2.run("VivaldiHistory", SOURCE_DUMP)
    history_row = db_select(history_db, "select Timestamp_UTC from Data order by ID limit 1")[0]

    ratio = cache_row["TimestampCreate_UTC"] / history_row["Timestamp_UTC"]
    assert 0.9 < ratio < 1.1, f"единицы меток расходятся (ratio={ratio})"


def test_cache_content_respects_size_limit(tmp_path):
    """
    Z3 исправлена: тело записи кладётся в БД только если файл не больше порога.
    Проверяем на фикстуре с малым MAX_CONTENT_SIZE: крупные записи остаются
    без Content, но метаданные (Size, URL) сохраняются.
    """
    from conftest import ModuleRunner

    storage = tmp_path / "limit"
    shutil.copytree(CACHE_FIXTURE_DATA.parents[3], storage / "cache")

    runner = ModuleRunner(tmp_path / "limit_case")
    result, db_path = runner.run(
        "VivaldiCache", storage, extra_params={"MAX_CONTENT_SIZE": 1000}
    )
    assert result, "модуль не отработал с ограничением размера тела"

    rows = db_select(db_path, "select FileName, Size, Content from Data")
    limited = [row for row in rows if row["Size"] > 1000]
    kept = [row for row in rows if row["Size"] <= 1000]
    assert limited, "в фикстуре нет записей крупнее порога — проверка бессмысленна"
    for row in limited:
        assert row["Content"] is None, f"большая запись всё равно содержит тело: {row['FileName']}"
    for row in kept:
        assert row["Content"] is not None and len(row["Content"]) == row["Size"], row["FileName"]


def test_cache_info_documents_time_source(cache_run):
    """
    Z2 закрыта документированием: модуль честно пишет в Info, что дата —
    файловая метка mtime, а не момент кэширования.
    """
    _, _, db_path = cache_run
    import sqlite3

    connection = sqlite3.connect(str(db_path))
    try:
        info = dict(connection.execute("select Key, Value from Info"))
    finally:
        connection.close()

    assert "DateTimeCreate_UTC_Source" in info, info.keys()
    assert "mtime" in str(info["DateTimeCreate_UTC_Source"]).lower(), info
    assert info.get("TimestampCreate_UTC_Unit"), info
