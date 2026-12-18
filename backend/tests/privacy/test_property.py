"""Property tests: for random synthetic PII in random sentences, the value never survives.

>= 500 examples per PII type (impl §5 exit criteria). Values are synthetic; Aadhaar numbers are
Verhoeff-valid.
"""

import re
import string

from hypothesis import given, settings
from hypothesis import strategies as st

from app.privacy import redact
from app.privacy.verhoeff import verhoeff_check_digit

SETTINGS = settings(max_examples=500, deadline=None)

TEMPLATES = [
    "My {label} is {v}, what is the exit load for HDFC Mid Cap?",
    "{v} - please check this",
    "Repeat: {v}. Again: {v}.",
    "kya {label} {v} chalega? exit load kitna hai",
    "(ref {v}) NAV of HDFC Large Cap on 04-Dec-2026",
    "{v}",
]
SEPARATORS = [" ", "-", "/", ".", "_", "  ", " - "]


def _compact(text: str) -> str:
    """Strip separators and case so a value can be searched for in any form."""
    return re.sub(r"[\s\-./_,]", "", text).lower()


def _group(value: str, size: int, sep: str) -> str:
    return sep.join(value[i : i + size] for i in range(0, len(value), size))


def _assert_removed(value: str, template: str, label: str) -> None:
    text = template.format(v=value, label=label)
    out = str(redact(text).text)
    assert "[REDACTED_" in out, f"nothing redacted for {label}"
    assert _compact(value) not in _compact(out), f"{label} value survived (form/template withheld)"


@st.composite
def pans(draw):
    v = (
        draw(st.text(string.ascii_uppercase, min_size=5, max_size=5))
        + draw(st.text(string.digits, min_size=4, max_size=4))
        + draw(st.text(string.ascii_uppercase, min_size=1, max_size=1))
    )
    form = draw(st.sampled_from(["plain", "lower", "dash_every", "groups"]))
    if form == "lower":
        return v.lower()
    if form == "dash_every":
        return "-".join(v)
    if form == "groups":
        return f"{v[:5]}{draw(st.sampled_from(SEPARATORS))}{v[5:9]}{draw(st.sampled_from(SEPARATORS))}{v[9]}"
    return v


@st.composite
def aadhaars(draw):
    body = draw(st.sampled_from("23456789")) + draw(st.text(string.digits, min_size=10, max_size=10))
    v = body + verhoeff_check_digit(body)
    return _group(v, 4, draw(st.sampled_from([""] + SEPARATORS)))


@st.composite
def accounts(draw):
    v = draw(st.text(string.digits, min_size=9, max_size=18))
    return _group(v, 4, draw(st.sampled_from([""] + SEPARATORS)))


@st.composite
def otps(draw):
    v = draw(st.text(string.digits, min_size=6, max_size=6))
    return draw(st.sampled_from([v, " ".join(v), f"{v[:3]} {v[3:]}"]))


@st.composite
def phones(draw):
    v = draw(st.sampled_from("6789")) + draw(st.text(string.digits, min_size=9, max_size=9))
    form = draw(st.sampled_from(["plain", "plus91", "plus91_dash", "five_five", "zero_prefix"]))
    return {
        "plain": v,
        "plus91": f"+91 {v[:5]} {v[5:]}",
        "plus91_dash": f"+91-{v}",
        "five_five": f"{v[:5]}{draw(st.sampled_from(SEPARATORS))}{v[5:]}",
        "zero_prefix": f"0{v[:5]} {v[5:]}",
    }[form]


@SETTINGS
@given(v=pans(), t=st.sampled_from(TEMPLATES))
def test_pan_never_survives(v, t):
    _assert_removed(v, t, "PAN")


@SETTINGS
@given(v=aadhaars(), t=st.sampled_from(TEMPLATES))
def test_aadhaar_never_survives(v, t):
    _assert_removed(v, t, "aadhaar")


@SETTINGS
@given(v=accounts(), t=st.sampled_from(TEMPLATES))
def test_account_number_never_survives(v, t):
    _assert_removed(v, t, "account number")


# No unit words (NAV, SIP, days, ...) near the number: a bare 6-digit number beside a unit is
# deliberately NOT treated as an OTP, so that "NAV of 118989" stays answerable (see test_otp.py).
OTP_TEMPLATES = [
    "My {label} is {v}, what is the exit load for HDFC Mid Cap?",
    "{label} {v} - please check this",
    "Repeat: {v}. Again: {v}.",
    "{v}",
]


@SETTINGS
@given(v=otps(), t=st.sampled_from(OTP_TEMPLATES))
def test_otp_never_survives(v, t):
    _assert_removed(v, t, "OTP")


@SETTINGS
@given(v=phones(), t=st.sampled_from(TEMPLATES))
def test_phone_never_survives(v, t):
    _assert_removed(v, t, "phone")
