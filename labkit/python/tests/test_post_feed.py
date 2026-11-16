"""拍の最初に出すフィードの状態（投稿が空いたら促す）."""

import datetime as dt
import json

from labkit.post import feed_lines


def _post(root, pid, created):
    d = root / ".lab" / "posts"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{pid}.json").write_text(json.dumps({"id": pid, "created": created}), encoding="utf-8")


def test_feed_nudges_when_no_post(project):
    lines = feed_lines(project)
    assert "0 本" in lines[0]
    assert any("空いている" in x for x in lines)


def test_feed_quiet_after_recent_post(project):
    now = dt.datetime(2026, 11, 16, 12, 0, tzinfo=dt.UTC)
    _post(project, "P001", "2026-11-16T09:00:00+00:00")
    lines = feed_lines(project, now=now)
    assert "1 本" in lines[0] and "3 時間前" in lines[0]
    assert not any("空いている" in x for x in lines)


def test_feed_nudges_after_quiet_hours(project):
    now = dt.datetime(2026, 11, 16, 12, 0, tzinfo=dt.UTC)
    _post(project, "P001", "2026-11-15T06:00:00+00:00")
    lines = feed_lines(project, now=now)
    assert "30 時間前" in lines[0]
    assert any("24 時間以上空いている" in x for x in lines)


def test_feed_quiet_hours_from_lab_toml(project):
    (project / "lab.toml").write_text(
        (project / "lab.toml").read_text(encoding="utf-8") + "[post]\nquiet_hours = 48\n", encoding="utf-8"
    )
    now = dt.datetime(2026, 11, 16, 12, 0, tzinfo=dt.UTC)
    _post(project, "P001", "2026-11-15T06:00:00+00:00")
    assert not any("空いている" in x for x in feed_lines(project, now=now))


def test_feed_quiet_hours_zero_disables(project):
    (project / "lab.toml").write_text(
        (project / "lab.toml").read_text(encoding="utf-8") + "[post]\nquiet_hours = 0\n", encoding="utf-8"
    )
    assert not any("空いている" in x for x in feed_lines(project))


def test_feed_counts_only_last_24_hours(project):
    now = dt.datetime(2026, 11, 16, 12, 0, tzinfo=dt.UTC)
    _post(project, "P001", "2026-11-15T06:00:00+00:00")
    _post(project, "P002", "2026-11-16T10:00:00+00:00")
    assert "直近 24 時間 1 本" in feed_lines(project, now=now)[0]
