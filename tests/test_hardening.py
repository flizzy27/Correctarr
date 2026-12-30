"""Faults found by going through everything that deletes, blocklists or imports."""
from __future__ import annotations

import sqlite3

from test_engine import FakeArr as EngineArr
from test_engine import QuietSab, aged, engine, with_sab  # noqa: F401
from test_rules import FakeArr, config

from app import settings as S
from app.rules import Finding, check_leftover_files, check_unpack_failed
from app.sab import SabError
from app.storage import MIGRATIONS, Store


class HistorySab(QuietSab):
    def __init__(self, *names):
        super().__init__()
        self.slots = [{"name": n, "nzo_id": f"id{i}"} for i, n in enumerate(names)]
        self.deleted = []

    def history(self, limit=200):
        return self.slots

    def close(self):
        pass

    def delete_history_entry(self, nzo_id, with_files=True):
        self.deleted.append(nzo_id)


def test_clearing_a_download_entry_needs_the_same_name(engine, monkeypatch):  # noqa: F811
    sab = HistorySab("Saw.II.2005.1080p.BluRay-GRP", "", "Saw.2004-GRP")
    with_sab(engine, monkeypatch, sab)
    monkeypatch.setattr(engine, "downloader", lambda entry: sab)
    assert engine._clear_client_entry("Saw") is None
    assert sab.deleted == []
    assert engine._clear_client_entry("Saw.2004-GRP")
    assert sab.deleted == ["id2"]


def test_a_short_name_does_not_blocklist_another_release(engine):  # noqa: F811
    class Arr(EngineArr):
        failed = []

        def history(self, page_size=200):
            return [{"id": 1, "eventType": "grabbed",
                     "sourceTitle": "Saw.II.2005.1080p.BluRay-GRP"}]

        def mark_grab_failed(self, history_id):
            self.failed.append(history_id)

    assert engine._blocklist_release(Arr(), "Saw") is False
    assert engine._blocklist_release(Arr(), "Saw.II.2005.1080p.BluRay-GRP") is True
    assert Arr.failed == [1]


def _unpack_finding(folder):
    return Finding(rule="unpack_failed", severity="warning", title=folder.name,
                   message="finding.unpack_failed", data={"path": str(folder)})


def test_an_unpack_folder_the_client_knows_again_is_not_deleted(
        engine, tmp_path, monkeypatch):  # noqa: F811
    folder = tmp_path / "_UNPACK_Film.2020.1080p-GRP"
    folder.mkdir()

    class Busy(QuietSab):
        def known_names(self):
            return {"Film.2020.1080p-GRP"}

    with_sab(engine, monkeypatch, Busy())
    cfg = S.defaults()
    cfg["cleanup_paths"] = [str(tmp_path)]
    result = engine._delete_path(_unpack_finding(folder), cfg, is_dry=False)
    assert result.state == "failed" and folder.exists()


def test_unpacking_is_not_judged_while_the_client_is_silent(tmp_path):
    ctx = {"import_candidates": [{"relativePath": "_UNPACK_Film.2020/a.mkv",
                                  "path": str(tmp_path)}],
           "downloader_reachable": False, "downloader_names": set()}
    assert check_unpack_failed(FakeArr(), ctx, config(unpack_timeout_hours=0)) == []


def _cleanup(tmp_path, **ctx):
    junk = tmp_path / "Film.2019.1080p-GRP"
    junk.mkdir()
    (junk / "a.rar").write_bytes(b"x")
    aged(junk)
    base = {"downloader_reachable": True, "downloader_names": set(),
            "all_queues": []}
    return check_leftover_files(FakeArr(), {**base, **ctx},
                                config(cleanup_paths=[str(tmp_path)]))


def test_nothing_is_suggested_while_a_service_queue_is_unread(tmp_path):
    found = _cleanup(tmp_path, queues_complete=False)
    assert [f.message for f in found] == ["finding.cleanup_queue_unknown"]


def test_the_whole_history_is_read_only_for_a_candidate(tmp_path):
    asked = []

    def everything():
        asked.append(True)
        return {"Film.2019.1080p-GRP"}            # far down in the history

    assert check_leftover_files(
        FakeArr(), {"downloader_reachable": True, "downloader_names": set(),
                    "all_names": everything, "all_queues": []},
        config(cleanup_paths=[str(tmp_path)])) == []
    assert asked == []                            # nothing there: nothing read
    assert _cleanup(tmp_path, all_names=everything) == []
    assert asked == [True]


def test_without_the_whole_history_nothing_is_called_debris(tmp_path):
    found = _cleanup(tmp_path, all_names=lambda: None)
    assert [f.message for f in found] == ["finding.cleanup_downloader_down"]


def test_a_pass_reads_only_the_recent_history(engine, tmp_path, monkeypatch):  # noqa: F811
    reads = []

    class Counting(QuietSab):
        def known_names(self):
            reads.append("all")
            return set()

        def recent_names(self):
            reads.append("recent")
            return set()

        def close(self):
            pass

    with_sab(engine, monkeypatch, Counting())
    cfg = {**engine.config(), "cleanup_paths": [str(tmp_path)]}
    ctx = engine._shared_context([EngineArr()], cfg, deep=False)
    assert reads == ["recent"]
    assert ctx["all_names"]() == set() and ctx["all_names"]() == set()
    assert reads == ["recent", "all"]


def test_a_failed_full_read_is_told_apart_from_an_empty_one(
        engine, tmp_path, monkeypatch):  # noqa: F811
    class Failing(QuietSab):
        def known_names(self):
            raise SabError("no history")

        def recent_names(self):
            return set()

        def close(self):
            pass

    with_sab(engine, monkeypatch, Failing())
    ctx = engine._shared_context([EngineArr()], engine.config(), deep=False)
    assert ctx["all_names"]() is None


def test_the_backup_before_a_migration_includes_the_write_ahead_log(tmp_path):
    path = tmp_path / "old.db"
    writer = sqlite3.connect(path)
    writer.execute("PRAGMA journal_mode=WAL")
    writer.execute("PRAGMA wal_autocheckpoint=0")
    for _number, sql in MIGRATIONS[:6]:
        writer.executescript(sql)
    writer.execute("INSERT INTO settings(key,value) VALUES('kept','1')")
    writer.execute("PRAGMA user_version=6")
    writer.commit()
    Store(path)                                  # the writer is still open
    copy = sqlite3.connect(f"{path}.v6.backup")
    assert copy.execute("SELECT value FROM settings WHERE key='kept'").fetchone()
    copy.close()
    writer.close()
