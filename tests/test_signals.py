"""Adversarial URL boundaries and sender formats, with no model or network involved."""

import pytest

from core.schemas import RedFlag
from core.signals import (
    analyze_url,
    collect_signals,
    extract_urls,
    parse_sender,
    validate_risk_quotes,
)


@pytest.mark.parametrize(
    "sender,kind,suffix",
    [
        ("JX-KOTAKB-S", "dlt_header", "S"),
        ("VM-SBIBNK-T", "dlt_header", "T"),
        ("VK-GOVINF-G", "dlt_header", "G"),
        ("JD-PROMO-P", "dlt_header", "P"),
        ("0000000000", "mobile", None),
        ("+910000000000", "mobile", None),
        ("+440000000000", "international", None),
        ("00440000000000", "international", None),
        (None, "missing", None),
        ("", "missing", None),
        ("Kotak Bank", "unknown", None),
        ("JX-BANK-S-extra", "unknown", None),
    ],
)
def test_sender_formats_are_supporting_shapes(sender, kind, suffix) -> None:
    result = parse_sender(sender)
    assert result.kind == kind and result.suffix == suffix


@pytest.mark.parametrize(
    "url,host",
    [
        ("https://kotak.bank.in/KBANKT/Fraud", "kotak.bank.in"),
        ("HTTPS://SBI.BANK.IN/path", "sbi.bank.in"),
        ("https://online.anybank.bank.in/path", "online.anybank.bank.in"),
        ("https://example.bank.in:443/", "example.bank.in"),
        ("example.bank.in/Fraud", "example.bank.in"),
        ("https://example.bank.in./", "example.bank.in"),
    ],
)
def test_bank_namespace_is_generic_and_label_bounded(url: str, host: str) -> None:
    fact, signals = analyze_url(url)
    assert fact.ascii_host == host
    assert fact.bank_namespace
    assert any(s.code == "restricted_bank_domain" and s.direction == "legit" for s in signals)


@pytest.mark.parametrize(
    "url,issue",
    [
        ("https://kotak.bank.in.evil.com/Fraud", "bank_namespace_deception"),
        ("https://kotak.bank.in@evil.com/Fraud", "url_userinfo"),
        ("https://evil.com@kotak.bank.in/Fraud", "url_userinfo"),
        ("https://kotak-fraud-help.com/Fraud", "bank_lookalike_domain"),
        ("http://kotak.bank.in/Fraud", "unencrypted_http"),
        ("https://bit.ly/FAKE_ONLY", "shortened_url"),
        ("https://192.0.2.1/Fraud", "ip_address_url"),
        ("https://[2001:db8::1]/Fraud", "ip_address_url"),
        ("https://3221225985/Fraud", "numeric_host"),
        ("https://kotаk-fraud-help.invalid/Fraud", "internationalized_host"),
        ("https://%6botak.bank.in/", "malformed_url"),
        ("https://kotak.bank.in:99999/", "malformed_url"),
        ("https://kotak.bank.in\\@evil.com", "malformed_url"),
        ("https://xn--.bank.in/", "malformed_url"),
        ("https://kotak.bank.in..", "malformed_url"),
        ("https://kotak.bank.in:8443/", "unusual_port"),
        ("ftp://kotak.bank.in/", "unexpected_scheme"),
    ],
)
def test_deceptive_or_unsafe_links_never_receive_bank_trust(url: str, issue: str) -> None:
    fact, signals = analyze_url(url)
    assert issue in fact.issues
    assert any(s.code == issue and s.direction == "scam" for s in signals)
    assert not any(s.code == "restricted_bank_domain" for s in signals)


def test_bank_name_in_path_or_query_is_not_the_destination() -> None:
    for url in ["https://evil.invalid/kotak.bank.in", "https://evil.invalid/?bank=kotak.bank.in"]:
        fact, signals = analyze_url(url)
        assert fact.ascii_host == "evil.invalid" and not fact.bank_namespace
        assert not any(s.direction == "legit" for s in signals)


def test_url_extraction_does_not_repair_invalid_root_dots_into_bank_trust() -> None:
    _, facts, signals = collect_signals("Visit https://sample.bank.in..")
    assert facts[0].issues == ["malformed_url"]
    assert not any(s.direction == "legit" for s in signals)


def test_punycode_and_unicode_versions_both_warn() -> None:
    hostname = "kotаk-fraud-help.invalid"
    for host in [hostname, hostname.encode("idna").decode("ascii")]:
        fact, signals = analyze_url("https://" + host)
        assert "internationalized_host" in fact.issues
        assert signals and not any(s.direction == "legit" for s in signals)


def test_official_link_with_redirect_still_shows_conflicting_evidence() -> None:
    fact, signals = analyze_url("https://sample.bank.in/?redirect=https%3A%2F%2Fevil.invalid")
    assert fact.bank_namespace and "external_redirect_target" in fact.issues
    assert {s.direction for s in signals} == {"legit", "scam"}


def test_large_query_does_not_crash_the_pipeline() -> None:
    fact, _ = analyze_url("https://sample.bank.in/?" + "&".join(["x=1"] * 1001))
    assert "excessive_query_fields" in fact.issues


def test_dlt_header_cannot_cancel_a_lookalike_link() -> None:
    _, _, signals = collect_signals("Open https://example-bank-help.invalid", "VM-SAMPLE-S")
    assert {s.direction for s in signals} == {"legit", "scam"}
    assert max(s.weight for s in signals if s.direction == "scam") > 12


@pytest.mark.parametrize(
    "host", ["kotak-fraud-help.invalid", "hdfc-login-help.invalid", "icici-refund-support.invalid"]
)
def test_support_site_impersonation_rule_applies_across_banks(host: str) -> None:
    fact, signals = analyze_url("https://" + host)
    assert "bank_support_lookalike" in fact.issues
    assert any(s.code == "bank_support_lookalike" and s.weight == 75 for s in signals)


def test_domain_evidence_outweighs_sender_and_ui_context() -> None:
    sender, urls, signals = collect_signals(
        "Debit completed. See https://sample.bank.in/Fraud",
        "JX-SAMPLE-S",
        ["Sender can't accept replies"],
    )
    weights = {s.code: s.weight for s in signals}
    assert sender.kind == "dlt_header" and urls[0].bank_namespace
    assert weights["restricted_bank_domain"] > weights["dlt_format"] > weights["non_reply_ui_label"]


def test_legacy_alias_and_government_namespaces_use_boundaries() -> None:
    assert any(s.direction == "legit" for s in analyze_url("https://www.hdfcbank.com")[1])
    assert not any(s.direction == "legit" for s in analyze_url("https://hdfcbank.com.evil.com")[1])
    assert any(s.code == "government_domain" for s in analyze_url("https://uidai.gov.in")[1])
    assert not any(s.direction == "legit" for s in analyze_url("https://uidai.gov.in.evil.com")[1])


def test_url_extraction_does_not_mistake_amounts_references_or_emails_for_links() -> None:
    assert extract_urls("Rs.246.00 on 07-11-26 Ref 000000000000 mail user@example.invalid") == []
    assert extract_urls("See (https://sample.bank.in/Fraud).") == ["https://sample.bank.in/Fraud"]
    assert extract_urls("Use sample.bank.in/Fraud or www.example.invalid/info") == [
        "sample.bank.in/Fraud",
        "www.example.invalid/info",
    ]


@pytest.mark.parametrize(
    "quote",
    [
        "Not done by you?",
        "Tap https://sample.bank.in/Fraud",
        "Not done by you? Tap https://sample.bank.in/Fraud",
        "Ref [FAKE_REF]",
        "Fraud",
        "Rs.246.00",
    ],
)
def test_neutral_alert_details_cannot_be_the_only_basis_for_a_red_flag(quote: str) -> None:
    facts = [analyze_url("https://sample.bank.in/Fraud")[0]]
    with pytest.raises(ValueError, match="Unsupported risk quote"):
        validate_risk_quotes([RedFlag(quote=quote, reason="Unsupported suspicion")], facts)


def test_protective_warning_fragment_is_not_a_disclosure_request() -> None:
    text = "[BANK] OTP [OTP_CODE]. Do not share this code with anyone, including bank staff."
    with pytest.raises(ValueError, match="Unsupported risk quote"):
        validate_risk_quotes([RedFlag(quote="including bank staff", reason="Unfounded")], [], text)


def test_negation_with_a_harmful_exception_is_not_whitelisted() -> None:
    text = "Do not share your OTP except with our agent."
    validate_risk_quotes(
        [RedFlag(quote=text[:-1], reason="Requests disclosure to agent")], [], text
    )


def test_adverse_demands_and_actual_bad_hosts_remain_valid_evidence() -> None:
    good, _ = analyze_url("https://sample.bank.in/Fraud")
    bad, _ = analyze_url("https://sample.bank.in.evil.invalid/Fraud")
    validate_risk_quotes(
        [
            RedFlag(quote="Tell our agent your OTP", reason="Disclosure demand"),
            RedFlag(quote=bad.url, reason="Deceptive host"),
        ],
        [good, bad],
    )
