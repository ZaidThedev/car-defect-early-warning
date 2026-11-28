"""The masking rules in src/build_labels.py, which run before tune_set.csv is committed."""

import duckdb
import pytest

from build_labels import MASK


def mask(text):
    return duckdb.execute(f"SELECT {MASK} FROM (SELECT ? AS raw_text)", [text]).fetchall()[0][0]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("call (714) 922 - 3276 today", "call [PHONE] today"),
        ("call 714-922-3276.", "call [PHONE]."),
        ("mail me at a.b@example.com", "mail me at [EMAIL]"),
        ("see https://example.com/x?y=1 now", "see [URL] now"),
        ("case 2026091700002 open", "case [NUMBER] open"),
        ("VIN 1HGCM82633A004352 here", "VIN [VIN] here"),
        ("the service manager John Smith said", "the service manager [NAME] said"),
        ("a rep named Chelsea said", "a rep named [NAME] said"),
    ],
)
def test_contact_details_are_masked(text, expected):
    assert mask(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "MODEL YEARS 2010-2013 AT 45-65 MPH",  # ranges are not phone numbers
        "THE SERVICE MANAGER SAID IT WAS FINE",  # all-caps words are not a name
        "drove 35,000 miles",
    ],
)
def test_ordinary_text_is_left_alone(text):
    assert mask(text) == text
