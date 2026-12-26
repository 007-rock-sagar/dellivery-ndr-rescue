from datetime import datetime, timedelta, timezone
from app.guardrails import (
    has_prohibited_promise,
    is_abusive,
    is_opt_out,
    resolve_reattempt_date,
    sanitize_agent_output,
    validate_pincode_format,
)

IST = timezone(timedelta(hours=5, minutes=30))


def test_opt_out_multilingual():
    assert is_opt_out("STOP")
    assert is_opt_out("stop please") is False or is_opt_out("stop")
    assert is_opt_out("रोको")
    assert is_opt_out("मैसेज बंद करो")
    assert is_opt_out("நிறுத்துங்கள்")
    assert not is_opt_out("Deliver tomorrow morning")


def test_abuse_detection():
    assert is_abusive("You people are useless idiots, stop wasting my time")
    assert is_abusive("Pagal ho kya")
    assert not is_abusive("Please deliver tomorrow evening")


def test_no_promise_guardrail():
    bad = "Sure, we will give you a 10% discount and free delivery!"
    assert has_prohibited_promise(bad)
    cleaned, replaced = sanitize_agent_output(bad, "en")
    assert replaced is True
    assert "discount" in cleaned.lower() and "cannot" in cleaned.lower()


def test_reattempt_date_bounds_and_no_sunday():
    # Saturday 2026-12-26 IST -> offset 1 is Sunday 2026-12-27 -> must shift to Monday 2026-12-28
    sat = datetime(2026, 12, 26, 12, 0, tzinfo=IST)
    date_str, err = resolve_reattempt_date(day_offset=1, now_ist=sat)
    assert err is None
    assert date_str == "2026-12-28"

    # Explicit Sunday rejected
    _, err_sun = resolve_reattempt_date(date_str="2026-12-27", now_ist=sat)
    assert err_sun == "sunday_not_allowed"

    # Out of range (>3 days) rejected
    _, err_oor = resolve_reattempt_date(day_offset=4, now_ist=sat)
    assert err_oor == "date_out_of_range"


def test_pincode_format():
    assert validate_pincode_format("560038")
    assert not validate_pincode_format("41102")
    assert not validate_pincode_format("011001")
