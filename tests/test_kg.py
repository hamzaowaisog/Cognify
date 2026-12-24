from cognify import kg


def test_utc_accepts_git_dates_in_both_forms():
    assert kg._utc("2026-11-25T23:30:07+05:00") == "2026-11-25T18:30:07Z"
    assert kg._utc("2026-01-03T12:00:00Z") == "2026-01-03T12:00:00Z"
