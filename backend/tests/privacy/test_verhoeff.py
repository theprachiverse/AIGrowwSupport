from app.privacy.verhoeff import verhoeff_check_digit, verhoeff_valid


def test_known_valid_number():
    assert verhoeff_valid("2363")  # classic worked example: 236 + check digit 3


def test_check_digit_round_trip():
    for body in ("236", "23456789012", "99999999999", "10000000000"):
        assert verhoeff_valid(body + verhoeff_check_digit(body))


def test_detects_single_digit_error_and_transposition():
    good = "23456789012" + verhoeff_check_digit("23456789012")
    bad = good[:-1] + str((int(good[-1]) + 1) % 10)
    assert not verhoeff_valid(bad)
    swapped = good[:3] + good[4] + good[3] + good[5:]
    assert not verhoeff_valid(swapped)
