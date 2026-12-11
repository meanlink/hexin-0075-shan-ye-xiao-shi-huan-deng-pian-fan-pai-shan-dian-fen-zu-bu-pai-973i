from domain.lightbox import (
    STATE_RETURNED,
    STATE_REREAD,
    STATE_SIGNABLE,
    classify_proof,
    drift_interval,
    priority_rank,
)


def test_drift_interval_subtracts_bounded_standard_offset():
    # Nominal 700; head/tail readings 705 and 715 imply +5..+15 drift.
    assert drift_interval(725, 700, 705, 715) == {
        "drift_low": 5,
        "drift_high": 15,
        "corrected_low": 710,
        "corrected_high": 720,
    }


def test_interval_wholly_inside_tolerance_is_signable():
    result = classify_proof(
        border_density=710, baseline_density=710,
        standard_nominal=700, head_reading=705, tail_reading=715)
    assert result["review_state"] == STATE_SIGNABLE
    assert result["verdict"] == "pass"


def test_interval_wholly_above_band_is_returned():
    result = classify_proof(
        border_density=800, baseline_density=710,
        standard_nominal=700, head_reading=705, tail_reading=715)
    assert result["review_state"] == STATE_RETURNED
    assert result["verdict"] == "control_drift"


def test_interval_crossing_upper_boundary_requires_reread():
    # Corrected interval is [730, 740]; acceptance ends at 735.
    result = classify_proof(
        border_density=745, baseline_density=710,
        standard_nominal=700, head_reading=705, tail_reading=715)
    assert result["review_state"] == STATE_REREAD
    assert result["interval"]["corrected_low"] == 730
    assert result["interval"]["corrected_high"] == 740


def test_interval_crossing_lower_boundary_requires_reread():
    # Corrected interval is [684, 694]; acceptance begins at 685.
    result = classify_proof(
        border_density=699, baseline_density=710,
        standard_nominal=700, head_reading=705, tail_reading=715)
    assert result["review_state"] == STATE_REREAD


def test_exact_tolerance_boundaries_are_accepted():
    # No drift: 685 and 735 are exactly 25 units from baseline 710.
    assert classify_proof(border_density=735, baseline_density=710,
                          standard_nominal=710, head_reading=710, tail_reading=710
                          )["review_state"] == STATE_SIGNABLE
    assert classify_proof(border_density=685, baseline_density=710,
                          standard_nominal=710, head_reading=710, tail_reading=710
                          )["review_state"] == STATE_SIGNABLE


def test_more_than_one_residual_flash_is_returned_even_if_density_passes():
    result = classify_proof(
        border_density=710, baseline_density=710,
        standard_nominal=700, head_reading=705, tail_reading=715,
        remaining_flashes=2)
    assert result["review_state"] == STATE_RETURNED
    assert result["verdict"] == "flash_remains"


def test_deadline_notes_have_deterministic_priority():
    assert priority_rank("今晚归还出借人") > priority_rank("当天上展") > priority_rank(None)
    assert priority_rank(priority="return_tonight") == 100
    assert priority_rank(priority="exhibition_today") == 90
