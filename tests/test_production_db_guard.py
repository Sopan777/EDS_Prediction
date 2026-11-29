"""
tests/test_production_db_guard.py
=================================
The test session must never modify the production databases
(``spectral_lab.db``, ``crin_lab.db``). tests/conftest.py records their
mtime/size at session start; this test checks them at this point of the run,
and ``pytest_sessionfinish`` checks them again after the last test.
"""
from tests.conftest import PRODUCTION_DBS, _PRODUCTION_STAT, _stat


def test_production_databases_untouched_so_far():
    import database

    assert "test" in database._db_path().name, f"database.py points at {database._db_path()}"
    for p in PRODUCTION_DBS:
        assert _PRODUCTION_STAT.get(str(p)) == _stat(p), f"{p.name} was modified by the test session"
