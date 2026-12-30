"""Contract test: FastAPI may finalize a request's DB connection from another thread."""

from __future__ import annotations

import threading

from backend import db


def test_connection_can_be_used_and_closed_from_another_thread(tmp_path):
    """`get_db` yields in one worker thread and closes in another.

    SQLite's default thread-affinity guard turns that hand-off into an
    intermittent 500 on every endpoint, so connections must be created with
    `check_same_thread=False` (one connection per request, never shared).
    """
    conn = db.connect(tmp_path / "thread.db")
    db.init_db(conn)

    errors: list[BaseException] = []

    def use_and_close():
        try:
            conn.execute("SELECT COUNT(*) FROM sessions").fetchone()
        except BaseException as exc:  # noqa: BLE001 - the test reports the failure
            errors.append(exc)
        finally:
            try:
                conn.close()
            except BaseException as exc:  # noqa: BLE001
                errors.append(exc)

    worker = threading.Thread(target=use_and_close)
    worker.start()
    worker.join()

    assert errors == []
