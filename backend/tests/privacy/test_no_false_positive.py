"""Factual questions must survive redaction intact (impl §5 exit criteria)."""

import pytest

from .util import counts, out

MUST_SURVIVE = [
    "exit load 1% within 365 days",
    "₹500 minimum SIP",
    "NAV 123.4567",
    "as of 31.03.2026",
    "SIP of Rs 1000",
    "2026",
    "HDFC Mid Cap Fund",
    "scheme code 118989",                        # public AMFI identifier, not an OTP
    "What is the NAV for AMFI scheme code 118989?",
    "scheme code is 119018",
    "NAV of 118989 today",
    "as on 2026-12-06",
    "NAV date 04-Dec-2026",
    "since 01/2026",
    "FY 2025-26 and FY 2025/26 and FY 2025-2026",
    "minimum investment Rs 1,00,000",
    "Rs 5,000 per month SIP",
    "AUM of 12,345 crore",
    "exit load is 1.00% if redeemed within 1 year",
    "HDFC Large Cap Fund expense ratio 0.99%",
    "ISIN INF179K01XQ0",
    "lock-in of 3 years for ELSS",
    "1 lakh lumpsum and 500 SIP",
    "SEBI circular dated 27.06.2024",
    # --- found by scanning the official corpus (SEBI, AMFI, Groww): ordinary prose and legal text ---
    "in the 1960s and the early-2000s tech crisis, and early 2000s again",
    "workers born in the 1960s who claim benefits",
    "Insolvency and Bankruptcy Code, 2016 shall apply",
    "an Act called the Depositories Act, 1996 extends to India",
    "circular IMD/DF/14/2014 dated June 19, 2014 11 SEBI circular follows",
    "under the Regulations, 2015. 11. The implementation date is fixed",
    "see 10.1.4. investor education and 2.12.6. further, for mobile applications 8.1. In order",
    "10.5.3. A certificate of compliance and 14.2.1.A Private Listed InvIT",
    "2,561,509 United States 137.5 35,016,907 OECD 86.7",
    "Securities and Exchange Board of India Act, 1992 (15 of 1992), after having",
]


@pytest.mark.parametrize("text", MUST_SURVIVE)
def test_legitimate_text_is_untouched(text):
    assert counts(text) == {}, f"over-redacted: {text!r} -> {out(text)!r}"
    assert out(text) == text
