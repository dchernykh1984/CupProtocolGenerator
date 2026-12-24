import pytest

from app.results import format_time, fraction_digits, normalize_bib, parse_value


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("12", 12.0),
        ("2,35", 2.35),
        (" 150 ", 150.0),
        ("8.43", 8.43),
        ("0:08.43", 8.43),
        ("0:08,43", 8.43),
        ("12:05", 725.0),
        ("1:02:33.4", 3753.4),
        # A race of a day or longer, as FinishProtocolGenerator writes it.
        ("1 day 02:03:04.5", 93784.5),
        ("2 days 00:00:01", 172801.0),
    ],
)
def test_a_result_is_a_number_or_a_time_in_seconds(text, value):
    assert parse_value(text) == pytest.approx(value)


@pytest.mark.parametrize(
    ("time", "seconds"),
    [("1:08.04", "68.04"), ("1:08.21", "68.21"), ("1:00:08.215", "3608.215")],
)
def test_a_time_is_the_very_number_its_seconds_are(time, seconds):
    # Equal results share a place: one time written two ways must not split it.
    assert parse_value(time) == parse_value(seconds)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "DNF",
        "dns",
        "-8.4",
        "8.4.3",
        "1:75",
        "1:60:00",
        "1 2",
        "1 day",
        "1 day 24:00:00",
        "abc",
    ],
)
def test_anything_else_is_no_result(text):
    assert parse_value(text) is None


@pytest.mark.parametrize(
    ("text", "bib"),
    [("007", "7"), (" 1 2 ", "12"), ("A7", "A7"), ("a7", "A7"), ("7\u00b2", "7\u00b2")],
)
def test_a_bib_is_compared_without_spaces_and_leading_zeros(text, bib):
    assert normalize_bib(text) == bib


@pytest.mark.parametrize(
    ("seconds", "decimals", "text"),
    [
        (17.299999999999997, 2, "0:17.30"),
        (125, 0, "2:05"),
        (59.96, 1, "1:00.0"),
        (3753.4, 1, "1:02:33.4"),
        (36000, 3, "10:00:00.000"),
        (-75.5, 1, "-1:15.5"),
    ],
)
def test_seconds_are_written_as_the_timing_tools_write_a_time(seconds, decimals, text):
    assert format_time(seconds, decimals) == text


@pytest.mark.parametrize(
    ("text", "digits"),
    [("8.40", 2), ("2,35", 2), ("1:02:33", 0), (" 1:02:33.4 ", 1), ("", 0)],
)
def test_a_result_says_how_many_digits_follow_its_dot(text, digits):
    assert fraction_digits(text) == digits
