"""Internal chunk ids and corpus titles must not trip the PII firewall (found live: ~22% of real prompts were blocked)."""

import pytest

from app.db.base import CleanJSONType
from app.llm.client import _guard_outbound
from app.privacy import PIILeakError, assert_clean, redact
from app.privacy.normalize import mask_chunk_ids
from app.retrieval.search import safe_title

# Real shapes from the index: an all-digit 6-run in the hash, and a slug that contains an account keyword.
IDS = [
    "uti:income-tax-rules-for-mutual-fund-investm:2:6e978245",
    "kotak:how-to-open-sip-account:5:5a229242",
    "kotak:dir-g:8:798349d5",
    "amfi:factsheetmay22:12:00123456",
]


@pytest.mark.parametrize("cid", IDS)
def test_outbound_guard_accepts_prompt_with_chunk_id(cid: str) -> None:
    _guard_outbound("system", [{"role": "user", "content": f"[chunk_id: {cid}] Exit load is a charge."}])


@pytest.mark.parametrize("cid", IDS)
def test_model_output_and_trace_json_accept_chunk_ids(cid: str) -> None:
    assert_clean(f'{{"citation_chunk_id": "{cid}"}}', what="rag output", allow_chunk_ids=True)
    assert CleanJSONType().process_bind_param({"tool": "read_chunk", "chunk_id": cid}, None)


def test_masking_keeps_length_and_neighbours() -> None:
    s = f"see [chunk_id: {IDS[0]}] then 9876543210"
    m = mask_chunk_ids(s)
    assert len(m) == len(s) and m.endswith("then 9876543210") and "978245" not in m


def test_real_pii_next_to_a_chunk_id_is_still_blocked() -> None:
    with pytest.raises(PIILeakError):
        _guard_outbound("s", [{"role": "user", "content": f"[chunk_id: {IDS[0]}] call 9876543210"}])
    with pytest.raises(PIILeakError):
        assert_clean(f"{IDS[1]} PAN ABCDE1234F", allow_chunk_ids=True)


def test_chunk_ids_are_not_exempt_by_default() -> None:
    """Human-written text (edits, reasons) and user input get no exemption: the flag is opt-in."""
    with pytest.raises(PIILeakError):
        assert_clean(f"see {IDS[0]}")
    assert "[REDACTED_" in redact(f"my otp is 123456 and {IDS[2]}").text


@pytest.mark.parametrize(
    "title", ["factsheetmay2220220531 070541", "sid sbi long term equity fund386480308ef94fa0b9113c8f2911e7f8"]
)
def test_filename_titles_become_clean(title: str) -> None:
    t = safe_title(title)
    assert t and not redact(t).had_pii


def test_normal_titles_are_untouched() -> None:
    assert (
        safe_title("Kotak Quant Fund - NAV & Returns | Direct - Growth")
        == "Kotak Quant Fund - NAV & Returns | Direct - Growth"
    )


def test_numeric_ids_in_a_structured_reply_are_not_pii_but_strings_still_are() -> None:
    from app.llm.client import _free_text

    ok = '{"body":"Fees confuse users","quote_review_ids":[8229,8339,8526],"actions":["Show a fee breakdown"]}'
    assert_clean(_free_text(ok), what="pulse", allow_chunk_ids=True)
    with pytest.raises(PIILeakError):
        assert_clean(_free_text('{"body":"call 9876543210","ids":[1,2]}'), what="pulse", allow_chunk_ids=True)
    with pytest.raises(PIILeakError):
        assert_clean(_free_text('{"actions":["my PAN ABCDE1234F"]}'), what="pulse", allow_chunk_ids=True)
    assert _free_text("not json 9876543210") == "not json 9876543210"


def test_source_ids_are_masked_too() -> None:
    row = {"text": "A charge of about 1%.", "chunk_id": IDS[0], "source_id": "src-cbcf031964"}
    assert CleanJSONType().process_bind_param([row], None)
    with pytest.raises(PIILeakError):
        CleanJSONType().process_bind_param([{**row, "text": "otp 123456"}], None)


def test_source_url_paths_are_masked_but_query_strings_are_not() -> None:
    url = "https://www.sbimf.com/docs/default-source/sid---sbi-balanced-advantage-fund94990070413c49458741c064b26bca8a.pdf"
    assert CleanJSONType().process_bind_param({"text": f"ref: A-2 {url}\n"}, None)
    _guard_outbound("s", [{"role": "user", "content": f"Source {url}."}])
    with pytest.raises(PIILeakError):
        assert_clean("https://example.com/page?phone=9876543210", allow_chunk_ids=True)
    with pytest.raises(PIILeakError):
        assert_clean(f"{url} and 9876543210", allow_chunk_ids=True)


def test_row_labels_in_our_review_blocks_are_not_phone_numbers() -> None:
    block = "[7853] login problem bad app\n[8063] sells PII to third parties, getting spam calls after uninstalling\n[8078] 2 kaudi ki frzi app"
    _guard_outbound("system", [{"role": "user", "content": block}])
    with pytest.raises(PIILeakError):  # a real number inside the review text is still caught
        _guard_outbound("system", [{"role": "user", "content": "[8063] spam calls from 9876543210 after uninstalling"}])


def test_outbound_guard_sees_decoded_text_not_json_escapes() -> None:
    """Found in the E2E run: an en dash serialised as \u2013 glued "2013" to the "30" after it and read as an OTP."""
    import json

    chunk = "Expenses not exceeding 0.30 per cent, if new inflows are at least \u2013 30 percent of gross new inflows."
    tool_result = json.dumps(
        [{"chunk_id": IDS[0], "title": "KIM", "excerpt": chunk}]
    )  # ensure_ascii=True, like rag_agent
    _guard_outbound("system", [{"role": "user", "content": [{"type": "tool_result", "content": tool_result}]}])
    with pytest.raises(PIILeakError):  # real PII inside a tool result is still found after decoding
        _guard_outbound(
            "system",
            [
                {
                    "role": "user",
                    "content": [{"type": "tool_result", "content": json.dumps([{"excerpt": "call 9876543210"}])}],
                }
            ],
        )
    with pytest.raises(PIILeakError):
        _guard_outbound("system", [{"role": "user", "content": "my PAN is ABCDE1234F"}])
