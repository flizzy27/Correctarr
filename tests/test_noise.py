"""One row per open finding, grouped reports, unreadable files and transcoders."""
from __future__ import annotations

import os
import sqlite3
import time
from datetime import UTC, datetime, timedelta

from test_engine import FakeArr as EngineArr
from test_engine import a_finding, engine, finding_rule, use_rules  # noqa: F401
from test_rules import FakeArr, config, queue_entry

from app import policy
from app.digest import compose, preview
from app.engine import identity
from app.notifications import Report, group_findings
from app.rules import (
    Finding,
    check_below_profile,
    check_detached_folder,
    check_leftover_files,
    check_missing_audio_language,
    check_profile_violation,
    check_stray_files,
    check_unmatched_files,
    check_unreadable_file,
)
from app.storage import MIGRATIONS, SCHEMA_VERSION, Store

CACHE = "The.Film.2018-TdarrCacheFile-a1b2.mkv"


# -- one row while it stays the same ----------------------------------------
def _age(store, hours):
    """Pretend everything recorded so far happened ``hours`` ago."""
    then = (datetime.now(UTC) - timedelta(hours=hours)).isoformat()
    with store._conn() as c:
        c.execute("UPDATE findings SET at=?, last_seen=?", (then, then))


class Row:
    def __init__(self, action=None, state=""):
        self.service, self.rule, self.severity = "radarr", "stalled", "warning"
        self.title, self.description = "The Film", "stalled"
        self.action = action
        self.data = {"_action": {"state": state}} if state else {}


def test_an_unchanged_finding_is_one_row_that_counts(tmp_path):
    store = Store(tmp_path / "a.db")
    for _ in range(3):
        store.record(Row("DRY RUN: would search", "dry"), "k", 12)
    rows = store.findings()
    assert len(rows) == 1 and rows[0]["times"] == 3
    assert rows[0]["last_seen"] > rows[0]["at"]
    assert store.times_found("k", 12) == 3


def test_a_pause_or_a_done_action_starts_a_new_row(tmp_path):
    store = Store(tmp_path / "a.db")
    store.record(Row(), "k", 12)
    _age(store, 13)
    store.record(Row(), "k", 12)                        # back after a pause
    assert len(store.findings()) == 2
    store.record(Row("search started", "done"), "k", 12)  # acted on
    assert len(store.findings()) == 3
    store.record(Row(), "k", 12)                        # not gone yet
    done = store.findings()[0]
    assert len(store.findings()) == 3
    assert done["action"] == "search started" and done["times"] == 2
    _age(store, 13)
    store.record(Row(), "k", 12)
    assert len(store.findings()) == 4


def test_passes_do_not_pile_up_rows(engine, monkeypatch):  # noqa: F811
    use_rules(monkeypatch, finding_rule("wrong_year", a_finding(), acts=True))
    monkeypatch.setattr(engine, "arr_services", lambda: [EngineArr()])
    engine.store.set("dry_run", True)
    for _ in range(4):
        engine.run()
    rows = engine.store.findings()
    assert len(rows) == 1 and rows[0]["times"] == 4
    assert identity(rows[0])[1] == rows[0]["key"]


def test_a_2_0_0_store_opens_without_losing_anything(tmp_path):
    path = tmp_path / "old.db"
    connection = sqlite3.connect(path)
    for _number, sql in MIGRATIONS[:6]:
        connection.executescript(sql)
    for n in range(3):
        connection.execute(
            "INSERT INTO findings(at,service,rule,severity,title,description,"
            "action,data) VALUES(?,?,?,?,?,?,?,?)",
            (f"2026-09-0{n + 1}T00:00:00+00:00", "radarr", "stalled", "warning",
             "Film", "d", None, '{"gb": 1}'))
    connection.execute("PRAGMA user_version=6")
    connection.commit()
    connection.close()

    store = Store(path)
    assert store.version() == SCHEMA_VERSION
    rows = store.findings()
    assert len(rows) == 3
    assert rows[0]["data"] == '{"gb": 1}' and rows[0]["times"] == 1
    store.record(Row(), "k", 12)
    assert len(store.findings()) == 4
    assert store.trim_findings(keep=2, days=0) == 2


# -- below_profile as one line per profile and reason -----------------------
def _below(title, profile="HD", reason="3D (-10000)"):
    return Finding(rule="below_profile", severity="warning", title=title,
                   message="finding.below_profile",
                   params={"profile": profile, "reason": reason})


def test_below_profile_is_reported_per_profile_and_reason():
    findings = [_below(f"Film {n}") for n in range(40)] + [_below("Other", "UHD")]
    lines = Report(groups=group_findings(findings), total=41, fixed=0).lines()
    assert [line for line in lines if line.startswith("•")] == [
        "• HD: 3D (-10000) × 40", "• Other"]
    assert not any("more" in line for line in lines)


def test_the_digest_groups_them_too(tmp_path):
    store = Store(tmp_path / "a.db")
    waiting = [{"rule": "below_profile", "severity": "warning", "title": f"F{n}",
                "data": {"_msg": "finding.below_profile",
                         "_params": {"profile": "HD", "reason": "3D"}}}
               for n in range(5)]
    summary = compose(store, period="weekly", waiting=waiting, paused=None)
    section = preview(summary)["sections"][0]
    assert section["count"] == 5
    assert [line["title"] for line in section["lines"]] == [
        "Existing file would be blocked today: HD: 3D × 5"]


# -- unreadable files --------------------------------------------------------
class UnreadableArr(EngineArr):
    def __init__(self):
        super().__init__()
        self.failed = []

    def history(self, page_size=200):
        return [{"id": 7, "eventType": "grabbed",
                 "sourceTitle": "The.Film.2018.1080p-GRP"}]

    def mark_grab_failed(self, history_id):
        self.failed.append(history_id)


def test_unreadable_file_keeps_its_release():
    ctx = {"items": [{"id": 1, "title": "Good", "movieFile": {"mediaInfo": {"x": 1}}},
                     {"id": 2, "title": "Bad", "movieFile": {
                         "relativePath": "Bad.mkv", "sceneName": "Bad.2018-GRP"}}]}
    found = check_unreadable_file(FakeArr(), ctx, config())
    assert found[0].data["release"] == "Bad.2018-GRP"


def test_unreadable_file_is_replaced_by_itself_only_after_enough_reports(
        engine, monkeypatch):  # noqa: F811
    finding = a_finding(rule="unreadable_file", message="finding.unreadable_file",
                        data={"item_id": 3, "file": "a.mkv",
                              "release": "The.Film.2018.1080p-GRP"})
    finding.entry_id = None
    use_rules(monkeypatch, finding_rule(
        "unreadable_file", finding, acts=True))
    arr = UnreadableArr()
    monkeypatch.setattr(engine, "arr_services", lambda: [arr])
    engine.store.set("dry_run", False)
    engine.run()
    engine.run()
    assert arr.failed == [] and arr.searched == []
    assert "policy.too_few_reports" in engine.store.findings()[0]["data"]
    engine.run()
    assert arr.failed == [7] and arr.searched == [[3]]


def test_unreadable_file_by_hand_asks_first_and_never_deletes():
    assert ("unreadable_file", "blocklist_and_search") in policy.NEEDS_CONFIRM
    assert "blocklist_and_search" not in policy.DESTRUCTIVE


# -- transcoders -------------------------------------------------------------
def _transcoded(languages="German"):
    """h264 release, since turned into a smaller HEVC file under a new name."""
    return {"sceneName": "The.Film.2018.German.DL.1080p.BluRay.x264-GRP",
            "relativePath": "The Film (2018) [HEVC].mkv", "size": 2 * 1024 ** 3,
            "mediaInfo": {"videoCodec": "x265", "audioLanguages": languages}}


def _refusing():
    formats = [{"name": n, "specifications": [
        {"implementation": "ReleaseTitleSpecification", "negate": False,
         "required": False, "fields": [{"name": "value", "value": rf"\b{n}\b"}]}]}
        for n in ("3D", "Xvid")]
    profile = {"id": 1, "name": "HD", "formatItems": [
        {"name": n, "score": -999999} for n in ("3D", "Xvid")]}
    return {"profiles": [profile], "formats": formats}


def test_a_transcoded_file_raises_nothing():
    ctx = {**_refusing(), "queue": [], "items": [
        {"id": 1, "title": "The Film", "qualityProfileId": 1,
         "movieFile": _transcoded()}]}
    cfg = config(audio_languages="German")
    for check in (check_below_profile, check_profile_violation,
                  check_missing_audio_language):
        assert check(FakeArr(), ctx, cfg) == []


def test_a_queued_release_is_not_judged_by_the_transcoded_file():
    ctx = {**_refusing(), "queue": [queue_entry("The.Film.2018.1080p.x264",
                                                movieFile=_transcoded())]}
    assert check_profile_violation(FakeArr(), ctx, config()) == []


def _old(path):
    then = time.time() - 30 * 86400
    os.utime(path, (then, then))


def test_a_folder_with_a_cache_file_is_left_alone(tmp_path):
    folder = tmp_path / "The.Film.2018" / "sub"
    folder.mkdir(parents=True)
    (folder / CACHE).write_bytes(b"x")
    _old(folder / CACHE)
    ctx = {"downloader_reachable": True, "downloader_names": set(),
           "all_queues": []}
    cfg = config(cleanup_paths=[str(tmp_path)])
    assert check_leftover_files(FakeArr(), ctx, cfg) == []
    (folder / CACHE).rename(folder / "debris.nfo")
    for directory in (folder, folder.parent):       # renaming touched it
        _old(directory)
    assert len(check_leftover_files(FakeArr(), ctx, cfg)) == 1


def test_cache_files_are_not_matched_or_counted(tmp_path):
    candidate = {"relativePath": f"The.Film.2018/{CACHE}", "path": f"/d/{CACHE}",
                 "rejections": [{"reason": "Unknown Movie"}]}
    ctx = {"import_candidates": [candidate], "items": []}
    assert check_unmatched_files(FakeArr(), ctx, config()) == []
    empty = tmp_path / "empty"
    empty.mkdir()
    assert check_detached_folder(FakeArr(), ctx,
                                 config(path_downloads=str(empty))) == []


def test_cache_files_are_not_strays(tmp_path):
    film = tmp_path / "The Film (2018)"
    film.mkdir()
    (film / CACHE).write_bytes(b"x")
    ctx = {"items": [{"id": 1, "title": "The Film",
                      "path": "/movies/The Film (2018)",
                      "movieFile": {"relativePath": "The.Film.mkv"}}],
           "root_folders": [{"path": "/movies"}]}
    cfg = config(path_movies=str(tmp_path))
    assert check_stray_files(FakeArr(), ctx, cfg) == []
    (film / "other.mkv").write_bytes(b"x")
    assert check_stray_files(FakeArr(), ctx, cfg)[0].data["counts"] == {"video": 1}
