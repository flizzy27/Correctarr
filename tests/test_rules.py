"""Tests for the rules themselves — especially the ones that delete.

``leftover_files`` is the only rule that removes data irreversibly. Every guard
it has is tested here, because the cost of one of them silently breaking is a
deleted film.
"""
from __future__ import annotations

import os
import time

import pytest

from app import compat, engine, rules
from app import settings as S
from app.rules import (
    check_api_changes,
    check_below_profile,
    check_collection_pack,
    check_cutoff_unmet,
    check_detached_folder,
    check_disk_space,
    check_downloader_disk_space,
    check_downloader_paused,
    check_grab_loop,
    check_leftover_files,
    check_manual_import,
    check_missing_audio_language,
    check_missing_items,
    check_not_an_upgrade,
    check_premature_grab,
    check_profile_violation,
    check_season_gaps,
    check_series_incomplete,
    check_stale_blocklist,
    check_stalled,
    check_unmatched_files,
    check_unpack_failed,
    check_unreadable_file,
    check_wrong_title,
    check_wrong_year,
)


class FakeArr:
    def __init__(self, kind="radarr", name="Radarr", deprecated=None):
        self.kind = kind
        self.name = name
        # The real client fills this in from response headers. The fake has to
        # carry it too, or a rule that reads it looks fine here and throws in
        # production — which is exactly what the empty-context test is for.
        self.observed = compat.Observed(version="5.0.0.1",
                                        deprecated=dict(deprecated or {}))


class FakeStore:
    """Just enough store for check_stalled."""

    def __init__(self, minutes=0.0):
        self.minutes = minutes
        self.pruned = None

    def check_progress(self, key, bytes_left):
        return self.minutes

    def prune_progress(self, active, prefix=""):
        self.pruned = active
        self.prefix = prefix


def config(**overrides):
    cfg = S.defaults()
    cfg["cleanup_paths"] = S.cleanup_paths(cfg)
    cfg.update(overrides)
    return cfg


def queue_entry(title, year=2018, item_id=1, state="downloading",
                size=10 * 1024 ** 3, left=0, messages=(), profile_id=1,
                item_title="The Film", **movie):
    return {
        "id": 99, "title": title, "size": size, "sizeleft": left,
        "trackedDownloadState": state,
        "statusMessages": [{"messages": list(messages)}] if messages else [],
        "quality": {"quality": {"resolution": 1080, "source": "bluray",
                                "modifier": "none"}},
        "movie": {"id": item_id, "title": item_title, "year": year,
                  "qualityProfileId": profile_id, **movie},
    }


# ===========================================================================
# Queue
# ===========================================================================
def test_wrong_year_flags_a_different_film():
    ctx = {"queue": [queue_entry("Halloween.2018.1080p", year=1978)]}
    found = check_wrong_year(FakeArr(), ctx, config())
    assert len(found) == 1
    assert found[0].severity == "error"
    assert "2018" in found[0].describe("en")


def test_wrong_year_ignores_a_release_without_a_year():
    ctx = {"queue": [queue_entry("Halloween.1080p.BluRay", year=1978)]}
    assert check_wrong_year(FakeArr(), ctx, config()) == []


def test_wrong_year_honours_the_tolerance():
    ctx = {"queue": [queue_entry("The.Film.2019.1080p", year=2018)]}
    assert check_wrong_year(FakeArr(), ctx, config(year_tolerance=1)) == []
    assert len(check_wrong_year(FakeArr(), ctx, config(year_tolerance=0))) == 1


def test_wrong_year_leaves_a_title_that_is_itself_a_year_alone():
    # "1917" states no release year, so there is nothing to contradict. The
    # naive reading compared 1917 with 2019 and blocklisted a good release.
    ctx = {"queue": [queue_entry("1917.German.DL.1080p.BluRay.x264-GROUP",
                                 year=2019, item_title="1917")]}
    assert check_wrong_year(FakeArr(), ctx, config()) == []


def test_wrong_year_accepts_the_premiere_year_the_service_holds():
    ctx = {"queue": [queue_entry("The.Witch.2015.1080p.BluRay-GROUP", year=2016,
                                 item_title="The Witch", secondaryYear=2015)]}
    assert check_wrong_year(FakeArr(), ctx, config(year_tolerance=0)) == []


def test_wrong_year_accepts_a_release_date_the_service_holds():
    # Cinema in late December, disc the following spring. Both years are real.
    ctx = {"queue": [queue_entry("Hidden.Figures.2017.1080p.BluRay-GROUP",
                                 year=2016, item_title="Hidden Figures",
                                 physicalRelease="2017-04-11T00:00:00Z")]}
    assert check_wrong_year(FakeArr(), ctx, config(year_tolerance=0)) == []


def test_wrong_year_carries_a_confidence_so_a_near_miss_can_be_treated_gently():
    close = {"queue": [queue_entry("The.Film.2015.1080p", year=2018)]}
    far = {"queue": [queue_entry("The.Film.1995.1080p", year=2018)]}
    gentle = check_wrong_year(FakeArr(), close, config())[0]
    obvious = check_wrong_year(FakeArr(), far, config())[0]
    assert gentle.data["confidence"] < 0.3
    assert obvious.data["confidence"] == 1.0


def test_wrong_title_says_nothing_without_the_item_list():
    """Without alternate titles there is no basis for a judgement, and every
    localised release would be a false positive."""
    ctx = {"queue": [queue_entry("Stichtag.2010.German")], "items": []}
    assert check_wrong_title(FakeArr(), ctx, config()) == []


def test_wrong_title_accepts_a_localised_title():
    ctx = {"queue": [queue_entry("Stichtag.2010.German.1080p", year=2010)],
           "items": [{"id": 1, "title": "Due Date", "originalTitle": "Due Date",
                      "alternateTitles": [{"title": "Stichtag"}]}]}
    assert check_wrong_title(FakeArr(), ctx, config()) == []


def test_wrong_title_flags_a_genuinely_different_name():
    ctx = {"queue": [queue_entry("Completely.Different.2010.1080p", year=2010)],
           "items": [{"id": 1, "title": "Due Date", "originalTitle": "Due Date",
                      "alternateTitles": []}]}
    assert len(check_wrong_title(FakeArr(), ctx, config())) == 1


def test_profile_violation_needs_a_blocking_score():
    profile = {"id": 1, "name": "HD", "formatItems": [
        {"name": "3D", "score": -999999}]}
    formats = [{"name": "3D", "specifications": [
        {"implementation": "ReleaseTitleSpecification", "negate": False,
         "required": False, "fields": [{"name": "value", "value": r"\b3D\b"}]}]}]
    ctx = {"queue": [queue_entry("The.Film.3D.2018.1080p")],
           "profiles": [profile], "formats": formats}
    found = check_profile_violation(FakeArr(), ctx, config())
    assert len(found) == 1
    assert "3D" in found[0].describe("en")

    ctx["queue"] = [queue_entry("The.Film.2018.1080p")]
    assert check_profile_violation(FakeArr(), ctx, config()) == []


def test_not_an_upgrade_needs_both_the_state_and_the_message():
    cfg = config()
    yes = {"queue": [queue_entry("X.2018", state="importPending",
                                 messages=["Not an upgrade for existing file"])]}
    assert len(check_not_an_upgrade(FakeArr(), yes, cfg)) == 1

    wrong_state = {"queue": [queue_entry("X.2018", state="downloading",
                                         messages=["Not an upgrade"])]}
    assert check_not_an_upgrade(FakeArr(), wrong_state, cfg) == []

    wrong_message = {"queue": [queue_entry("X.2018", state="importPending",
                                           messages=["Something else"])]}
    assert check_not_an_upgrade(FakeArr(), wrong_message, cfg) == []


def test_stalled_ignores_a_download_that_has_not_started():
    """The client works its queue in order, so almost every entry has zero
    bytes. That is normal and must never be reported."""
    store = FakeStore(minutes=999)
    ctx = {"queue": [queue_entry("X.2018", size=1000, left=1000)], "store": store}
    assert check_stalled(FakeArr(), ctx, config()) == []


def test_stalled_ignores_a_finished_download():
    store = FakeStore(minutes=999)
    ctx = {"queue": [queue_entry("X.2018", size=1000, left=0)], "store": store}
    assert check_stalled(FakeArr(), ctx, config()) == []


def test_stalled_reports_one_that_stopped_half_way():
    store = FakeStore(minutes=200)
    ctx = {"queue": [queue_entry("X.2018", size=1000, left=400)], "store": store}
    found = check_stalled(FakeArr(), ctx, config(stalled_minutes=120))
    assert len(found) == 1
    assert "60" in found[0].describe("en")        # 60 percent done


def test_stalled_prunes_entries_that_left_the_queue():
    store = FakeStore()
    check_stalled(FakeArr(), {"queue": [], "store": store}, config())
    assert store.pruned == set()


def test_grab_loop_counts_only_recent_grabs():
    now = time.time()
    recent = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(now - 3600))
    old = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(now - 60 * 3600))
    ctx = {"history": [{"eventType": "grabbed", "date": recent, "movieId": 1,
                        "sourceTitle": "X"} for _ in range(4)]
                      + [{"eventType": "grabbed", "date": old, "movieId": 2,
                          "sourceTitle": "Y"} for _ in range(9)],
           "items": [{"id": 1, "title": "The Film"}]}
    found = check_grab_loop(FakeArr(), ctx, config(loop_grabs=4, loop_hours=12))
    assert len(found) == 1
    assert found[0].title == "The Film"


# ===========================================================================
# Import
# ===========================================================================
def test_manual_import_only_when_year_and_title_both_fit():
    cfg = config()
    good = {"queue": [queue_entry("The.Film.2018.1080p", year=2018,
                                  state="importBlocked",
                                  messages=["One or more movies expected in this release were not imported or missing, manual import required"])]}
    assert len(check_manual_import(FakeArr(), good, cfg)) == 1

    bad_year = {"queue": [queue_entry("The.Film.1999.1080p", year=2018,
                                      state="importBlocked",
                                      messages=["manual import required"])]}
    assert check_manual_import(FakeArr(), bad_year, cfg) == []


def test_detached_folder_uses_the_configured_path(tmp_path):
    """Earlier the listing was fetched against a hard coded /downloads and
    checked against the configured path. The moment anyone changed it, that was
    a false alarm."""
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    cfg = config(path_downloads=str(downloads))

    # Files reported, folder empty here -> detached
    ctx = {"import_candidates": [{"relativePath": "a/b.mkv"}]}
    assert len(check_detached_folder(FakeArr(), ctx, cfg)) == 1

    # Folder has content -> fine
    (downloads / "something").mkdir()
    assert check_detached_folder(FakeArr(), ctx, cfg) == []


def test_detached_folder_says_nothing_when_the_path_is_missing():
    """Not mounted is not the same as detached, and guessing would be wrong."""
    ctx = {"import_candidates": [{"relativePath": "a/b.mkv"}]}
    assert check_detached_folder(FakeArr(), ctx, config(path_downloads="/nope")) == []


def _unpack_folder(tmp_path, name, video_mb=0, age_hours=0.0):
    folder = tmp_path / name
    folder.mkdir()
    if video_mb:
        (folder / "film.mkv").write_bytes(b"\0" * (video_mb * 1024 * 1024))
    if age_hours:
        old = time.time() - age_hours * 3600
        os.utime(folder, (old, old))
    return folder


def test_unpack_running_is_never_reported(tmp_path):
    """_UNPACK_ is what the folder is called WHILE unpacking. An early build
    reported every one of them and produced nothing but noise."""
    _unpack_folder(tmp_path, "_UNPACK_Film.2020", age_hours=10)
    cfg = config(path_downloads=str(tmp_path))
    cfg["cleanup_paths"] = [str(tmp_path)]
    ctx = {"import_candidates": [{"relativePath": "_UNPACK_Film.2020/film.mkv",
                                  "path": str(tmp_path / "_UNPACK_Film.2020/film.mkv")}],
           "downloader_names": {"Film.2020"}}          # the client still knows it
    assert check_unpack_failed(FakeArr(), ctx, cfg) == []


def test_unpack_with_a_finished_video_is_left_to_the_import_rule(tmp_path):
    _unpack_folder(tmp_path, "_UNPACK_Film.2020", video_mb=400, age_hours=10)
    cfg = config(path_downloads=str(tmp_path), trash_video_mb=300)
    cfg["cleanup_paths"] = [str(tmp_path)]
    ctx = {"import_candidates": [{"relativePath": "_UNPACK_Film.2020/film.mkv",
                                  "path": str(tmp_path / "_UNPACK_Film.2020/film.mkv")}],
           "downloader_names": set()}
    assert check_unpack_failed(FakeArr(), ctx, cfg) == []


def test_unpack_genuinely_failed_is_reported(tmp_path):
    _unpack_folder(tmp_path, "_UNPACK_Film.2020", age_hours=10)
    cfg = config(path_downloads=str(tmp_path), unpack_timeout_hours=2)
    cfg["cleanup_paths"] = [str(tmp_path)]
    ctx = {"import_candidates": [{"relativePath": "_UNPACK_Film.2020/film.rar",
                                  "path": str(tmp_path / "_UNPACK_Film.2020/film.rar")}],
           "downloader_names": set()}
    found = check_unpack_failed(FakeArr(), ctx, cfg)
    assert len(found) == 1
    assert found[0].data["videos"] == 0


def test_unpack_too_young_is_not_reported_yet(tmp_path):
    _unpack_folder(tmp_path, "_UNPACK_Film.2020", age_hours=0.1)
    cfg = config(path_downloads=str(tmp_path), unpack_timeout_hours=2)
    cfg["cleanup_paths"] = [str(tmp_path)]
    ctx = {"import_candidates": [{"relativePath": "_UNPACK_Film.2020/film.rar",
                                  "path": str(tmp_path / "_UNPACK_Film.2020/film.rar")}],
           "downloader_names": set()}
    assert check_unpack_failed(FakeArr(), ctx, cfg) == []


# ===========================================================================
# Cleanup — the only rule that deletes
# ===========================================================================
def _debris(tmp_path, name, files=(), age_hours=48.0):
    folder = tmp_path / name
    folder.mkdir()
    for file_name, size in files:
        (folder / file_name).write_bytes(b"\0" * size)
    old = time.time() - age_hours * 3600
    for path in list(folder.rglob("*")) + [folder]:
        os.utime(path, (old, old))
    return folder


def _cleanup_ctx(**overrides):
    ctx = {"downloader_names": set(), "downloader_reachable": True,
           "all_queues": []}
    ctx.update(overrides)
    return ctx


def test_cleanup_does_nothing_without_a_download_client(tmp_path):
    """The decisive guard. The client creates the folder when a download is
    queued, not when it starts — so age alone is dangerous."""
    _debris(tmp_path, "Junk", [("a.rar", 10)])
    cfg = config()
    cfg["cleanup_paths"] = [str(tmp_path)]

    for state in (None, False):
        found = check_leftover_files(
            FakeArr(), _cleanup_ctx(downloader_reachable=state), cfg)
        assert len(found) == 1
        assert found[0].severity == "info"
        assert found[0].data == {}            # nothing proposed for deletion


def test_cleanup_does_nothing_without_a_configured_path():
    cfg = config()
    cfg["cleanup_paths"] = []
    found = check_leftover_files(FakeArr(), _cleanup_ctx(), cfg)
    assert len(found) == 1
    assert found[0].data == {}


def test_cleanup_spares_a_folder_the_client_still_knows(tmp_path):
    _debris(tmp_path, "Film.2020.Group", [("a.rar", 10)])
    cfg = config()
    cfg["cleanup_paths"] = [str(tmp_path)]
    ctx = _cleanup_ctx(downloader_names={"Film.2020.Group"})
    assert check_leftover_files(FakeArr(), ctx, cfg) == []


def test_cleanup_spares_a_folder_an_arr_queue_still_names(tmp_path):
    _debris(tmp_path, "Film.2020.Group", [("a.rar", 10)])
    cfg = config()
    cfg["cleanup_paths"] = [str(tmp_path)]
    ctx = _cleanup_ctx(all_queues=[{"title": "Film.2020.Group"}])
    assert check_leftover_files(FakeArr(), ctx, cfg) == []


def test_cleanup_spares_a_folder_holding_a_usable_video(tmp_path):
    _debris(tmp_path, "Film.2020", [("film.mkv", 5 * 1024 * 1024)])
    cfg = config(trash_video_mb=1)
    cfg["cleanup_paths"] = [str(tmp_path)]
    assert check_leftover_files(FakeArr(), _cleanup_ctx(), cfg) == []


def test_cleanup_reports_archive_remnants(tmp_path):
    _debris(tmp_path, "Film.2020", [("a.rar", 10), ("a.par2", 10)])
    cfg = config()
    cfg["cleanup_paths"] = [str(tmp_path)]
    found = check_leftover_files(FakeArr(), _cleanup_ctx(), cfg)
    assert len(found) == 1
    assert found[0].data["files"] == 2


def test_cleanup_reports_an_empty_folder_sooner(tmp_path):
    _debris(tmp_path, "Empty", [], age_hours=3)
    cfg = config(trash_age_hours=24, trash_empty_hours=2)
    cfg["cleanup_paths"] = [str(tmp_path)]
    found = check_leftover_files(FakeArr(), _cleanup_ctx(), cfg)
    assert len(found) == 1


def test_cleanup_waits_the_full_time_for_a_folder_with_content(tmp_path):
    _debris(tmp_path, "Junk", [("a.rar", 10)], age_hours=3)
    cfg = config(trash_age_hours=24, trash_empty_hours=2)
    cfg["cleanup_paths"] = [str(tmp_path)]
    assert check_leftover_files(FakeArr(), _cleanup_ctx(), cfg) == []


def test_cleanup_always_reports_a_failed_folder(tmp_path):
    _debris(tmp_path, "_FAILED_Film.2020", [("film.mkv", 5 * 1024 * 1024)])
    cfg = config(trash_video_mb=1)
    cfg["cleanup_paths"] = [str(tmp_path)]
    found = check_leftover_files(FakeArr(), _cleanup_ctx(), cfg)
    assert len(found) == 1


@pytest.mark.skipif(os.name == "nt", reason="symlinks need privileges on Windows")
def test_cleanup_never_follows_a_symlink(tmp_path):
    """A symlink pointing at the library must never be walked, let alone
    deleted."""
    outside = tmp_path / "library"
    outside.mkdir()
    (outside / "precious.mkv").write_bytes(b"\0" * 100)
    area = tmp_path / "downloads"
    area.mkdir()
    (area / "link").symlink_to(outside, target_is_directory=True)
    old = time.time() - 48 * 3600
    os.utime(area / "link", (old, old), follow_symlinks=False)

    cfg = config()
    cfg["cleanup_paths"] = [str(area)]
    assert check_leftover_files(FakeArr(), _cleanup_ctx(), cfg) == []


def test_cleanup_only_looks_inside_the_configured_directory(tmp_path):
    inside = tmp_path / "downloads"
    inside.mkdir()
    _debris(inside, "Junk", [("a.rar", 10)])
    other = tmp_path / "elsewhere"
    other.mkdir()
    _debris(other, "AlsoJunk", [("a.rar", 10)])

    cfg = config()
    cfg["cleanup_paths"] = [str(inside)]
    found = check_leftover_files(FakeArr(), _cleanup_ctx(), cfg)
    assert [f.title for f in found] == ["Junk"]


# ===========================================================================
# Library
# ===========================================================================
def test_audio_language_rule_is_silent_until_configured():
    """There is no sensible default for which languages matter."""
    ctx = {"items": [{"id": 1, "title": "X", "movieFile": {
        "mediaInfo": {"audioLanguages": "English"}}}]}
    assert check_missing_audio_language(FakeArr(), ctx, config()) == []


def test_audio_language_rule_flags_a_missing_language():
    ctx = {"items": [{"id": 1, "title": "X", "movieFile": {
        "mediaInfo": {"audioLanguages": "English"}}}]}
    found = check_missing_audio_language(FakeArr(), ctx,
                                         config(audio_languages="German"))
    assert len(found) == 1


def test_audio_language_rule_accepts_a_match():
    ctx = {"items": [{"id": 1, "title": "X", "movieFile": {
        "mediaInfo": {"audioLanguages": "German / English"}}}]}
    assert check_missing_audio_language(
        FakeArr(), ctx, config(audio_languages="German, English")) == []


def test_audio_language_rule_says_nothing_without_media_info():
    ctx = {"items": [{"id": 1, "title": "X", "movieFile": {"mediaInfo": {}}}]}
    assert check_missing_audio_language(
        FakeArr(), ctx, config(audio_languages="German")) == []


def test_below_profile_ignores_a_pure_size_shortfall():
    """The lower bounds in a profile say what should still be GRABBED. They are
    not a verdict on what is already there — measured, that would be 170 of 189
    findings."""
    profile = {"id": 1, "name": "HD", "formatItems": [
        {"name": "Under 5 GB", "score": -999999}]}
    formats = [{"name": "Under 5 GB", "specifications": [
        {"implementation": "SizeSpecification", "negate": False, "required": False,
         "fields": [{"name": "min", "value": 0}, {"name": "max", "value": 5}]}]}]
    ctx = {"items": [{"id": 1, "title": "X", "qualityProfileId": 1,
                      "movieFile": {"sceneName": "X.2018.1080p", "size": 2 * 1024 ** 3,
                                    "quality": {"quality": {"resolution": 1080}}}}],
           "profiles": [profile], "formats": formats}
    assert check_below_profile(FakeArr(), ctx, config()) == []


# ===========================================================================
# Download client and system
# ===========================================================================
def test_downloader_paused_is_reported():
    ctx = {"downloaders": [{"name": "SAB", "status": {"paused": True}, "waiting": 5}]}
    found = check_downloader_paused(FakeArr(), ctx, config())
    assert len(found) == 1
    assert "5" in found[0].describe("en")


def test_downloader_running_is_not_reported():
    ctx = {"downloaders": [{"name": "SAB", "status": {"paused": False}, "waiting": 5}]}
    assert check_downloader_paused(FakeArr(), ctx, config()) == []


def test_downloader_disk_space_escalates_below_half():
    ctx = {"downloaders": [{"name": "SAB", "status": {"diskspace1": "100"}}]}
    found = check_downloader_disk_space(FakeArr(), ctx, config(disk_threshold_gb=250))
    assert found[0].severity == "error"

    ctx = {"downloaders": [{"name": "SAB", "status": {"diskspace1": "200"}}]}
    found = check_downloader_disk_space(FakeArr(), ctx, config(disk_threshold_gb=250))
    assert found[0].severity == "warning"


def test_downloader_disk_space_survives_a_missing_number():
    ctx = {"downloaders": [{"name": "SAB", "status": {"diskspace1": None}}]}
    assert check_downloader_disk_space(FakeArr(), ctx, config()) == []


def test_disk_space_only_looks_at_root_folders():
    ctx = {"disk_space": [{"path": "/mnt/user/films", "freeSpace": 10 * 1024 ** 3,
                           "totalSpace": 100 * 1024 ** 3},
                          {"path": "/somewhere/else", "freeSpace": 1,
                           "totalSpace": 100 * 1024 ** 3}],
           "root_folders": [{"path": "/mnt/user/films"}]}
    found = check_disk_space(FakeArr(), ctx, config(disk_threshold_gb=250))
    assert [f.title for f in found] == ["/mnt/user/films"]


# ===========================================================================
# Unmatched files
# ===========================================================================
def test_unmatched_file_is_imported_when_it_is_an_improvement():
    item = {"id": 7, "title": "Crank", "year": 2006, "qualityProfileId": 1,
            "originalTitle": "Crank", "alternateTitles": [{"title": "Crank 1"}],
            "_kind": "radarr"}
    from app.matching import build_candidates
    ctx = {"import_candidates": [{
               "relativePath": "Crank.I.2006.German.1080p.BluRay-ABC/film.mkv",
               "path": "/downloads/Crank.I.2006.German.1080p.BluRay-ABC/film.mkv",
               "size": 8 * 1024 ** 3, "dateAdded": "2020-01-01T00:00:00Z",
               "rejections": [{"reason": "Unknown movie"}],
               "quality": {"quality": {"resolution": 1080}}}],
           "match_candidates": build_candidates([item]),
           "profiles": [{"id": 1, "name": "HD", "formatItems": []}],
           "formats": [], "history": [], "items": [item],
           "downloader_names": set()}
    found = check_unmatched_files(FakeArr(), ctx, config())
    assert len(found) == 1
    assert found[0].data["todo"] == "import"
    assert found[0].data["item_id"] == 7


def test_unmatched_file_gives_up_only_after_the_waiting_time():
    ctx = {"import_candidates": [{
               "relativePath": "Total.Nonsense.Name/film.mkv",
               "path": "/downloads/Total.Nonsense.Name/film.mkv",
               "size": 1, "dateAdded": "2020-01-01T00:00:00Z",
               "rejections": [{"reason": "Unknown movie"}]}],
           "match_candidates": [], "profiles": [], "formats": [],
           "history": [], "items": [], "downloader_names": set()}
    # No history entry means no id to search for, so nothing is proposed.
    found = check_unmatched_files(FakeArr(), ctx, config(give_up_hours=6))
    assert len(found) == 1
    assert found[0].data["todo"] is None

    off = check_unmatched_files(FakeArr(), ctx, config(give_up_hours=0))
    assert off[0].severity == "info"


def test_unmatched_file_keeps_the_service_of_the_matched_item():
    """A series belongs to Sonarr even when the folder was listed through
    Radarr. Without this the import lands on the wrong service."""
    item = {"id": 3, "title": "Some Show", "year": 2019, "qualityProfileId": 1,
            "originalTitle": "Some Show", "alternateTitles": [],
            "_kind": "sonarr"}
    from app.matching import build_candidates
    ctx = {"import_candidates": [{
               "relativePath": "Some.Show.2019.1080p-ABC/file.mkv",
               "path": "/downloads/Some.Show.2019.1080p-ABC/file.mkv",
               "size": 1, "dateAdded": "2020-01-01T00:00:00Z",
               "rejections": [{"reason": "Unknown series"}],
               "quality": {"quality": {"resolution": 1080}}}],
           "match_candidates": build_candidates([item]),
           "profiles": [{"id": 1, "name": "HD", "formatItems": []}],
           "formats": [], "history": [], "items": [item],
           "downloader_names": set()}
    found = check_unmatched_files(FakeArr(kind="radarr"), ctx, config())
    assert found[0].service == "sonarr"


# ===========================================================================
# General guarantees
# ===========================================================================
@pytest.mark.parametrize("rule", rules.ALL, ids=lambda r: r.name)
def test_every_rule_survives_an_empty_context(rule):
    """A missing key must never take the whole run down. The engine catches
    exceptions, but a rule that always throws is a silent hole."""
    ctx = {"queue": [], "profiles": [], "formats": [], "items": [],
           "missing": [], "disk_space": [], "root_folders": [], "history": [],
           "import_candidates": [], "downloaders": [], "indexer_state": [],
           "all_queues": [], "downloader_names": set(),
           "downloader_reachable": None, "match_candidates": None,
           "health": [], "store": FakeStore()}
    cfg = config()
    cfg["cleanup_paths"] = []
    result = rule.check(FakeArr(), ctx, cfg)
    assert isinstance(result, list)
    for finding in result:
        assert finding.describe("en")
        assert finding.describe("de")


# ---------------------------------------------------------------------------
# Field names that are on their way out
# ---------------------------------------------------------------------------
def test_both_spellings_of_the_remaining_size_are_read():
    from app.rules import size_left
    # What the services send today, and what they have announced as its
    # replacement. Reading only one of the two would mean the stalled rule
    # stops working on the day the rename lands.
    assert size_left({"sizeleft": 1500}) == 1500.0
    assert size_left({"sizeLeft": 1500}) == 1500.0
    assert size_left({}) == 0.0
    assert size_left({"sizeleft": None}) == 0.0
    assert size_left({"sizeleft": "not a number"}) == 0.0


# ---------------------------------------------------------------------------
# Advance warning about the services changing
# ---------------------------------------------------------------------------
def test_a_replaced_api_call_is_reported_before_it_breaks():
    arr = FakeArr(deprecated={"queue": 12})
    found = check_api_changes(arr, {}, config())
    assert len(found) == 1
    assert found[0].severity == "info"
    assert "queue" in found[0].describe("en")
    assert found[0].data["count"] == 12


def test_nothing_is_reported_while_everything_is_current():
    assert check_api_changes(FakeArr(), {}, config()) == []


# ---------------------------------------------------------------------------
# Storage the services report per mount, not per library folder
# ---------------------------------------------------------------------------
def test_disk_space_recognises_the_mount_a_root_folder_sits_on():
    """The two are not the same kind of path.

    A service answers the disk question per mount, and the mount is usually
    shorter than the library folder on it — often just "/". Comparing the two
    strings for equality discarded every row on such an install, which
    switched the whole rule off without saying so.
    """
    ctx = {"disk_space": [{"path": "/", "freeSpace": 10 * 1024 ** 3,
                           "totalSpace": 100 * 1024 ** 3}],
           "root_folders": [{"path": "/mnt/user/films"}]}
    found = check_disk_space(FakeArr(), ctx, config(disk_threshold_gb=250))
    assert [f.title for f in found] == ["/"]


def test_disk_space_reports_everything_when_nothing_lines_up():
    """A filter that removes every row is not a filter, it is an off switch."""
    ctx = {"disk_space": [{"path": "/data", "freeSpace": 1,
                           "totalSpace": 100 * 1024 ** 3}],
           "root_folders": [{"path": "/completely/elsewhere"}]}
    found = check_disk_space(FakeArr(), ctx, config(disk_threshold_gb=250))
    assert [f.title for f in found] == ["/data"]


# ---------------------------------------------------------------------------
# Missing items: the two services answer with different things
# ---------------------------------------------------------------------------
def test_missing_movies_carry_the_movie_id():
    ctx = {"missing": [{"id": 77, "title": "The Film", "year": 2019}]}
    found = check_missing_items(FakeArr("radarr"), ctx, config())
    assert found[0].data["item_id"] == 77
    assert found[0].title == "The Film"


def test_missing_episodes_carry_the_series_id_not_the_episode_id():
    """Sonarr answers with episodes, where ``id`` is the episode.

    Reading it as a series id meant an episode id was handed to a series
    search: with luck a different series was searched for, without it the
    service refused the command outright.
    """
    ctx = {"missing": [{"id": 5001, "seriesId": 12, "seasonNumber": 2,
                        "episodeNumber": 7,
                        "series": {"id": 12, "title": "The Series", "year": 2016}}]}
    found = check_missing_items(FakeArr("sonarr"), ctx, config())
    assert found[0].data["item_id"] == 12
    assert found[0].data["episode_ids"] == [5001]
    assert found[0].title == "The Series — Season 2"


def test_nine_missing_episodes_of_one_season_are_one_finding():
    """Nine identical lines saying the same thing bury everything else."""
    ctx = {"missing": [{"id": 5000 + n, "seriesId": 12, "seasonNumber": 2,
                        "episodeNumber": n,
                        "series": {"id": 12, "title": "The Series"}}
                       for n in range(2, 11)]}
    found = check_missing_items(FakeArr("sonarr"), ctx, config())
    assert len(found) == 1
    assert found[0].data["count"] == 9
    assert "E02–E10" in found[0].describe("en")


def test_two_seasons_are_two_findings():
    ctx = {"missing": [{"id": 1, "seriesId": 12, "seasonNumber": 1,
                        "episodeNumber": 1, "series": {"id": 12, "title": "X"}},
                       {"id": 2, "seriesId": 12, "seasonNumber": 2,
                        "episodeNumber": 1, "series": {"id": 12, "title": "X"}}]}
    assert len(check_missing_items(FakeArr("sonarr"), ctx, config())) == 2


# ---------------------------------------------------------------------------
# Saying which quality, rather than "?"
# ---------------------------------------------------------------------------
PROFILE = {"id": 1, "name": "HD-1080p", "cutoff": 9,
           "items": [{"quality": {"id": 4, "name": "HDTV-720p"}},
                     {"id": 1000, "name": "WEB 1080p", "items": [
                         {"quality": {"id": 9, "name": "WEBDL-1080p"}}]}]}


def test_the_cutoff_is_named_by_the_quality_it_stops_at():
    from app.rules import cutoff_of
    assert cutoff_of(PROFILE) == "WEBDL-1080p"
    # A group is named by what is in it, not by its own name: profile
    # managers name the group after the profile, and "the profile 1080p
    # Heimkino would like 1080p Heimkino" was the entire explanation.
    assert cutoff_of({"id": 1, "cutoff": 1000, "items": PROFILE["items"]}) == "WEBDL-1080p"
    assert cutoff_of({"name": "x"}) == ""


def test_a_movie_below_its_cutoff_names_both_qualities():
    """"Below the quality the profile asks for" names neither of them, which
    leaves a page of identical sentences and nothing to decide from."""
    ctx = {"profiles": [PROFILE],
           "below_cutoff": [{"id": 4, "title": "The Film", "year": 2019,
                             "qualityProfileId": 1,
                             "movieFile": {"quality": {"quality": {"name": "SDTV"}}}}]}
    found = check_cutoff_unmet(FakeArr(), ctx, config())
    said = found[0].describe("en")
    assert "SDTV" in said and "WEBDL-1080p" in said and "HD-1080p" in said
    assert "?" not in said


def test_a_season_below_its_cutoff_is_one_line_not_twenty():
    rows = [{"id": 5000 + n, "seriesId": 12, "seasonNumber": 2, "episodeNumber": n,
             "series": {"id": 12, "title": "The Series", "qualityProfileId": 1},
             "episodeFile": {"quality": {"quality": {"name": "HDTV-720p"}}}}
            for n in range(2, 8)]
    found = check_cutoff_unmet(FakeArr("sonarr"), {"profiles": [PROFILE],
                                                  "below_cutoff": rows}, config())
    assert len(found) == 1
    said = found[0].describe("en")
    assert "HDTV-720p" in said and "WEBDL-1080p" in said
    assert found[0].data["episode_ids"] == [5000 + n for n in range(2, 8)]
    assert found[0].title == "The Series — Season 2"


def test_stalled_prunes_only_its_own_service():
    store = FakeStore(minutes=0)
    arr = FakeArr()
    arr.service_id = 7
    check_stalled(arr, {"queue": [], "store": store}, config())
    assert store.prefix == "7:"


# ===========================================================================
# Series: what the library rules can see now
# ===========================================================================
def _series(**over):
    base = {"id": 3, "title": "The Series", "year": 2015, "monitored": True,
            "qualityProfileId": 1, "ended": False,
            "seasons": [], "statistics": {}}
    base.update(over)
    return base


def _season(number, have, total, monitored=True):
    return {"seasonNumber": number, "monitored": monitored,
            "statistics": {"episodeFileCount": have, "episodeCount": total}}


def test_a_series_file_can_lack_a_language_too():
    """The question was never Radarr-only; only the answer was.

    A movie carries its file on itself, a series carries none of them. Three
    library rules were written against ``movieFile`` and were therefore marked
    "Radarr only" — not because a series file cannot lack a language, but
    because nothing had fetched it.
    """
    ctx = {"items": [_series()],
           "files": [{"seriesId": 3, "relativePath": "Season 01/ep01.mkv",
                      "mediaInfo": {"audioLanguages": "English"}}]}
    found = check_missing_audio_language(FakeArr("sonarr"), ctx,
                                         config(audio_languages="German"))
    assert len(found) == 1
    assert "ep01.mkv" in found[0].title


def test_a_series_file_that_cannot_be_read_is_reported():
    # A second file that was read: with none read at all, analysing files is
    # switched off in the service and nothing can be concluded.
    ctx = {"items": [_series()],
           "files": [{"seriesId": 3, "relativePath": "Season 01/ep01.mkv"},
                     {"seriesId": 3, "relativePath": "Season 01/ep02.mkv",
                      "mediaInfo": {"audioLanguages": "eng"}}]}
    found = check_unreadable_file(FakeArr("sonarr"), ctx, config())
    assert len(found) == 1
    assert found[0].data["item_id"] == 3


def test_a_file_belonging_to_no_series_in_the_list_is_left_alone():
    ctx = {"items": [_series()], "files": [{"seriesId": 999, "relativePath": "x.mkv"}]}
    assert check_unreadable_file(FakeArr("sonarr"), ctx, config()) == []


# ---------------------------------------------------------------------------
# Season gaps
# ---------------------------------------------------------------------------
def test_a_half_imported_season_is_reported():
    ctx = {"items": [_series(seasons=[_season(2, 8, 10)])]}
    found = check_season_gaps(FakeArr("sonarr"), ctx, config())
    assert len(found) == 1
    assert found[0].data == {"item_id": 3, "season": 2, "missing": 2,
                             "have": 8, "total": 10}


def test_a_season_nobody_has_started_is_not_a_gap():
    """Nothing downloaded yet is a list, not a hole."""
    ctx = {"items": [_series(seasons=[_season(2, 0, 10)])]}
    assert check_season_gaps(FakeArr("sonarr"), ctx, config()) == []


def test_a_complete_season_says_nothing():
    ctx = {"items": [_series(seasons=[_season(1, 10, 10)])]}
    assert check_season_gaps(FakeArr("sonarr"), ctx, config()) == []


def test_an_unmonitored_season_is_not_a_gap():
    ctx = {"items": [_series(seasons=[_season(1, 3, 10, monitored=False)])]}
    assert check_season_gaps(FakeArr("sonarr"), ctx, config()) == []


# ---------------------------------------------------------------------------
# A series that has finished and is still incomplete
# ---------------------------------------------------------------------------
def test_a_finished_series_with_holes_is_reported():
    ctx = {"items": [_series(ended=True,
                             statistics={"episodeFileCount": 40, "episodeCount": 46})]}
    found = check_series_incomplete(FakeArr("sonarr"), ctx, config())
    assert found[0].data["missing"] == 6


def test_a_running_series_with_holes_is_left_to_the_gap_rule():
    ctx = {"items": [_series(ended=False,
                             statistics={"episodeFileCount": 40, "episodeCount": 46})]}
    assert check_series_incomplete(FakeArr("sonarr"), ctx, config()) == []


# ---------------------------------------------------------------------------
# A release for something that is not out yet
# ---------------------------------------------------------------------------
def _in_days(days):
    from datetime import UTC, datetime, timedelta
    return (datetime.now(UTC) + timedelta(days=days)).isoformat()


def test_a_release_for_a_film_that_is_not_out_is_reported():
    entry = {"id": 1, "title": "The.Film.2026.1080p.BluRay",
             "size": 8 * 1024 ** 3,
             "movie": {"id": 1, "title": "The Film", "inCinemas": _in_days(30)}}
    found = check_premature_grab(FakeArr(), {"queue": [entry]}, config())
    assert len(found) == 1
    assert found[0].severity == "error"
    assert found[0].data["confidence"] == 1.0


def test_something_that_came_out_this_morning_is_not_a_fake():
    """Release dates carry no time zone and nothing comes out at midnight UTC."""
    entry = {"id": 1, "title": "The.Film.1080p", "size": 1,
             "movie": {"id": 1, "title": "The Film",
                       "digitalRelease": _in_days(0.4)}}
    assert check_premature_grab(FakeArr(), {"queue": [entry]}, config()) == []


def test_an_episode_that_has_not_aired_is_reported():
    entry = {"id": 1, "title": "The.Series.S09E01.1080p", "size": 1,
             "series": {"id": 3, "title": "The Series"},
             "episode": {"id": 90, "airDateUtc": _in_days(9)}}
    found = check_premature_grab(FakeArr("sonarr"), {"queue": [entry]}, config())
    assert len(found) == 1
    assert found[0].data["days_early"] == 9.0


def test_an_item_with_no_dates_at_all_is_not_evidence_of_anything():
    entry = {"id": 1, "title": "The.Film.1080p", "size": 1,
             "movie": {"id": 1, "title": "The Film"}}
    assert check_premature_grab(FakeArr(), {"queue": [entry]}, config()) == []


def test_the_earliest_date_wins():
    """Out in cinemas is out, whatever the disc date says."""
    entry = {"id": 1, "title": "The.Film.1080p", "size": 1,
             "movie": {"id": 1, "title": "The Film",
                       "inCinemas": "2019-01-01", "physicalRelease": _in_days(40)}}
    assert check_premature_grab(FakeArr(), {"queue": [entry]}, config()) == []


# ---------------------------------------------------------------------------
# An old refusal nobody ever reviews
# ---------------------------------------------------------------------------
def _long_ago(days):
    from datetime import UTC, datetime, timedelta
    return (datetime.now(UTC) - timedelta(days=days)).isoformat()


def test_an_old_refusal_for_something_still_missing_is_questioned():
    ctx = {"items": [{"id": 1, "title": "The Film", "hasFile": False}],
           "blocklist": [{"id": 7, "movieId": 1, "sourceTitle": "The.Film.1080p",
                          "date": _long_ago(120), "indexer": "Somewhere"}]}
    found = check_stale_blocklist(FakeArr(), ctx, config())
    assert len(found) == 1
    assert found[0].data["blocklist_id"] == 7


def test_a_refusal_for_something_that_has_since_arrived_is_doing_its_job():
    ctx = {"items": [{"id": 1, "title": "The Film", "hasFile": True}],
           "blocklist": [{"id": 7, "movieId": 1, "sourceTitle": "x",
                          "date": _long_ago(120)}]}
    assert check_stale_blocklist(FakeArr(), ctx, config()) == []


def test_a_recent_refusal_is_left_alone():
    ctx = {"items": [{"id": 1, "title": "The Film", "hasFile": False}],
           "blocklist": [{"id": 7, "movieId": 1, "sourceTitle": "x",
                          "date": _long_ago(3)}]}
    assert check_stale_blocklist(FakeArr(), ctx, config()) == []


def test_the_blocklist_check_can_be_switched_off():
    ctx = {"items": [{"id": 1, "hasFile": False}],
           "blocklist": [{"id": 7, "movieId": 1, "date": _long_ago(900)}]}
    assert check_stale_blocklist(FakeArr(), ctx,
                                 config(blocklist_stale_days=0)) == []


# ---------------------------------------------------------------------------
# Below the cutoff
# ---------------------------------------------------------------------------
def test_a_movie_below_its_cutoff_carries_the_movie_id():
    ctx = {"below_cutoff": [{"id": 4, "title": "The Film", "year": 2019,
                             "movieFile": {"quality": {"quality": {"name": "SDTV"}}}}]}
    found = check_cutoff_unmet(FakeArr(), ctx, config())
    assert found[0].data["item_id"] == 4
    assert "SDTV" in found[0].describe("en")


def test_an_episode_below_its_cutoff_carries_the_series_id():
    ctx = {"below_cutoff": [{"id": 5001, "seriesId": 3, "seasonNumber": 1,
                             "episodeNumber": 2,
                             "series": {"id": 3, "title": "The Series"}}]}
    found = check_cutoff_unmet(FakeArr("sonarr"), ctx, config())
    assert found[0].data["item_id"] == 3
    assert found[0].data["episode_ids"] == [5001]


# ---------------------------------------------------------------------------
# Manual import for a series
# ---------------------------------------------------------------------------
def test_an_episode_release_does_not_have_to_state_a_year():
    """A film release states the year it came out. An episode states an episode.

    Demanding a year of it meant this rule could never fire for a series at
    all: every episode sat waiting for somebody to press the button by hand.
    """
    entry = queue_entry("The.Series.S03E04.1080p.WEB-DL", item_id=3,
                        state="importBlocked",
                        messages=("One or more episodes... manual import",))
    entry["series"] = {"id": 3, "title": "The Series", "year": 2015,
                       "firstAired": "2015-03-04", "seasons": []}
    entry.pop("movie", None)
    found = check_manual_import(FakeArr("sonarr"), {"queue": [entry]}, config())
    assert len(found) == 1


def test_a_mixed_library_yields_both_kinds_of_file():
    """The shared state holds every service's library at once.

    A helper that picked its branch from the connection it was handed would
    answer for one kind and stay silent about the other, which is the whole
    failure this replaced.
    """
    from app.rules import _library_files
    ctx = {"items": [{"id": 1, "title": "The Film",
                      "movieFile": {"relativePath": "film.mkv"}},
                     _series()],
           "files": [{"seriesId": 3, "relativePath": "Season 01/ep01.mkv"}]}
    labels = [label for _item, _file, label in _library_files(FakeArr(), ctx)]
    assert labels == ["The Film", "The Series — ep01.mkv"]


# ===========================================================================
# A box set when one film was asked for
# ===========================================================================
def test_a_box_set_in_the_queue_is_reported():
    """Nothing else catches this: the year is right and the name does start
    with the title — it simply carries on and names four more."""
    entry = queue_entry(
        "Transformers.2007-2018.COMPLETE.UHD.BluRay.2160p.TrueHD.Atmos-GRP",
        year=2007, item_title="Transformers", size=68 * 1024 ** 3)
    found = check_collection_pack(FakeArr(), {"queue": [entry]}, config())
    assert len(found) == 1
    assert found[0].severity == "error"
    assert found[0].data["confidence"] >= 0.8
    assert found[0].data["span"] == "2007\u20132018"
    assert "2007\u20132018" in found[0].describe("en")


def test_the_single_film_that_should_be_grabbed_instead_is_left_alone():
    entry = queue_entry("Transformers.2007.2160p.UHD.BluRay.x265-GRP",
                        year=2007, item_title="Transformers")
    assert check_collection_pack(FakeArr(), {"queue": [entry]}, config()) == []


def test_a_year_in_the_films_own_title_is_not_a_box_set():
    entry = queue_entry("Blade.Runner.2049.2017.2160p.UHD.BluRay-GRP",
                        year=2017, item_title="Blade Runner 2049")
    assert check_collection_pack(FakeArr(), {"queue": [entry]}, config()) == []


def test_the_box_set_finding_carries_what_the_action_needs():
    entry = queue_entry("Rocky.I-V.1976-1990.1080p.BluRay-GRP",
                        year=1976, item_title="Rocky")
    found = check_collection_pack(FakeArr(), {"queue": [entry]}, config())
    # Blocklisting needs the queue entry; searching again needs the film.
    assert found[0].entry_id == entry["id"]
    assert found[0].data["item_id"] == 1
    assert found[0].data["release"] == entry["title"]


# ===========================================================================
# Download loops
# ===========================================================================
def _spec(implementation, **fields):
    return {"implementation": implementation, "negate": False, "required": False,
            "fields": [{"name": k, "value": v} for k, v in fields.items()]}


LOOP_FORMATS = [
    {"name": "TrueHD", "specifications": [
        _spec("ReleaseTitleSpecification", value="truehd")]},
    {"name": "Under 5 GB", "specifications": [
        _spec("SizeSpecification", min=0, max=5)]},
]
LOOP_PROFILE = {"id": 1, "name": "HD", "minUpgradeFormatScore": 100, "formatItems": [
    {"name": "TrueHD", "score": 500}, {"name": "AC3", "score": -145000},
    {"name": "Under 5 GB", "score": -3000}]}


class ParsingArr(FakeArr):
    def __init__(self, formats, item_id=1, kind="radarr"):
        super().__init__(kind=kind)
        self.asked = []
        self.answer = {("movie" if kind == "radarr" else "series"): {"id": item_id},
                       "customFormats": [{"name": n} for n in formats]}

    def parse(self, title):
        self.asked.append(title)
        return self.answer


@pytest.fixture(autouse=True)
def _forget_parsed_releases():
    rules.PARSED.clear()


def season_ctx(episodes):
    ctx = loop_ctx(0, [])
    del ctx["items"][0]["movieFile"]
    movie_file = ctx.pop("movie_files")[0]
    ctx["files"] = [{**movie_file, "seriesId": 1, "sceneName": f"X.S01E{n:02}.TrueHD",
                     "relativePath": f"X S01E{n:02}.mkv"}
                    for n in range(1, episodes + 1)]
    return ctx


def test_episodes_with_the_same_cause_are_one_finding_with_a_steady_key():
    arr = ParsingArr(["TrueHD"], kind="sonarr")
    ten = rules.check_file_scores_below_release(arr, season_ctx(10), config())
    nine = rules.check_file_scores_below_release(arr, season_ctx(9), config())
    assert [f.params["episodes"] for f in ten + nine] == [10, 9]
    assert engine._record_key(ten[0]) == engine._record_key(nine[0])
    assert "Only on the file" not in ten[0].describe("en")


def test_a_release_is_parsed_once_until_the_formats_change():
    arr = ParsingArr(["TrueHD"])
    for _ in range(2):
        rules.check_file_scores_below_release(arr, loop_ctx(0, []), config())
    assert len(arr.asked) == 1
    ctx = loop_ctx(0, [])
    ctx["formats"] = [*LOOP_FORMATS, {"name": "New", "specifications": []}]
    rules.check_file_scores_below_release(arr, ctx, config())
    assert len(arr.asked) == 2


def loop_ctx(score, in_file, release="X.2018.TrueHD.1080p"):
    """Shaped like Radarr: the movie list carries the file without its score
    and formats, only ``moviefile`` has those."""
    listed = {"id": 7, "movieId": 1, "sceneName": release}
    return {"profiles": [LOOP_PROFILE], "formats": LOOP_FORMATS, "items": [{
        "id": 1, "title": "X", "qualityProfileId": 1, "movieFile": listed}],
        "movie_files": [{**listed, "customFormatScore": score,
                         "customFormats": [{"name": n} for n in in_file]}]}


def test_a_file_scoring_below_its_release_names_what_differs():
    arr = ParsingArr(["TrueHD"])
    found = rules.check_file_scores_below_release(
        arr, loop_ctx(-145000, ["AC3"]), config())
    assert len(found) == 1
    assert found[0].params["missing"] == "TrueHD (+500)"
    assert found[0].params["added"] == "AC3 (-145000)"


def test_a_file_scoring_below_its_release_is_found_on_a_series_too():
    ctx = loop_ctx(0, [])
    del ctx["items"][0]["movieFile"]
    ctx["files"] = [{**ctx.pop("movie_files")[0], "seriesId": 1}]
    found = rules.check_file_scores_below_release(
        ParsingArr(["TrueHD"], kind="sonarr"), ctx, config())
    assert len(found) == 1


def test_a_size_penalty_is_not_part_of_the_comparison():
    """/parse knows no size, so the penalty is only ever on the file."""
    arr = ParsingArr(["TrueHD"])
    ctx = loop_ctx(-2500, ["TrueHD", "Under 5 GB"])
    assert rules.check_file_scores_below_release(arr, ctx, config()) == []
    assert arr.asked == []


def test_only_candidates_are_put_to_the_service():
    arr = ParsingArr(["TrueHD"])
    assert rules.check_file_scores_below_release(
        arr, loop_ctx(500, ["TrueHD"]), config()) == []
    assert arr.asked == []


@pytest.mark.parametrize("arr", [ParsingArr(["TrueHD"], item_id=2), ParsingArr([])])
def test_no_verdict_for_another_title_or_an_unconfirmed_candidate(arr):
    assert rules.check_file_scores_below_release(
        arr, loop_ctx(0, []), config()) == []
    assert arr.asked


def test_no_verdict_without_a_scene_name():
    arr = ParsingArr(["TrueHD"])
    assert rules.check_file_scores_below_release(
        arr, loop_ctx(0, [], release=None), config()) == []


def _import(download, days=1, episode=None, release="X.2018.1080p"):
    moment = time.time() - days * 86400
    return {"eventType": "downloadFolderImported", "movieId": 1,
            "episodeId": episode, "sourceTitle": release, "downloadId": download,
            "date": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(moment))}


def test_one_release_imported_from_two_downloads_is_a_slow_loop():
    ctx = {"items": [{"id": 1, "title": "X"}],
           "imports": [_import("a", 1), _import("b", 60)]}
    found = check_grab_loop(FakeArr(), ctx, config())
    assert [f.params["count"] for f in found] == [2]


def test_several_imports_from_one_download_are_not_a_loop():
    ctx = {"imports": [_import("a", episode=1), _import("a", episode=2),
                       _import("A", episode=1)]}
    assert check_grab_loop(FakeArr(), ctx, config()) == []


def test_an_import_outside_the_window_does_not_count():
    ctx = {"imports": [_import("a", 1), _import("b", 100)]}
    assert check_grab_loop(FakeArr(), ctx, config(loop_repeat_days=90)) == []


def _size_penalty(score, low=0, high=5):
    return {"profiles": [{**LOOP_PROFILE, "formatItems": [
        {"name": "Small", "score": score}]}], "formats": [{"name": "Small",
            "specifications": [_spec("SizeSpecification", min=low, max=high)]}]}


def test_a_heavy_penalty_for_small_files_is_reported():
    found = rules.check_size_penalty_loop(FakeArr(), _size_penalty(-100), config())
    assert len(found) == 1
    assert "5 GB" in found[0].describe("en")


@pytest.mark.parametrize("ctx", [
    _size_penalty(-99), _size_penalty(-500, low=40, high=2000), _size_penalty(500)])
def test_other_size_formats_are_left_alone(ctx):
    assert rules.check_size_penalty_loop(FakeArr(), ctx, config()) == []
