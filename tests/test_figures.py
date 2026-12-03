import pytest

from meeting_notes.figures import numbers, unsaid_numbers
from meeting_notes.summary import ActionItem, Summary


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("$120,000 total", [("$120,000", 120000)]),
        ("about 120k", [("120k", 120000)]),
        ("1.5 million", [("1.5 million", 1500000)]),
        ("$80-90k", [("$80", 80000), ("90k", 90000)]),
        ("a hundred and twenty thousand", [("a hundred and twenty thousand", 120000)]),
        ("eighty to ninety thousand", [("eighty", 80000), ("ninety thousand", 90000)]),
        ("$1.2–1.5M", [("$1.2", 1200000), ("1.5M", 1500000)]),
        ("80 - $90k", [("80", 80000), ("$90k", 90000)]),
        ("$100,000-1.5M", [("$100,000", 100000), ("1.5M", 1500000)]),
        ("$500-2k", [("$500", 500), ("2k", 2000)]),
        ("eight hundred to two thousand", [("eight hundred", 800), ("two thousand", 2000)]),
        ("$2-2k", [("$2", 2000), ("2k", 2000)]),
        ("twenty-five people", [("twenty-five", 25)]),
        ("a hundred plus", [("a hundred", 100)]),
        ("the forty, seventy", [("forty", 40), ("seventy", 70)]),
        ("five six", [("five", 5), ("six", 6)]),
        ("[00:00:30] Sam: hi", []),
        ("and a few more", []),
    ],
)
def test_finds_numbers_in_digits_and_words(text: str, expected: list[tuple[str, float]]):
    assert list(numbers(text)) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("seventy point five hours", [("seventy point five", 70.5)]),
        ("seventy point zero five six", [("seventy point zero five six", 70.056)]),
        ("twenty-five point five", [("twenty-five point five", 25.5)]),
        ("70 point five", [("70 point five", 70.5)]),
        ("SEVENTY\tPOINT\tFIVE", [("SEVENTY\tPOINT\tFIVE", 70.5)]),
        (
            "one hundred and twenty point zero zero five",
            [("one hundred and twenty point zero zero five", 120.005)],
        ),
        (
            "seventy point zero zero zero zero zero zero four",
            [("seventy point zero zero zero zero zero zero four", 70.0000004)],
        ),
        ("one point five million", [("one point five million", 1500000)]),
        ("zero point zero seven million", [("zero point zero seven million", 70000)]),
        ("one point zero zero five thousand", [("one point zero zero five thousand", 1005)]),
        (
            "seventy point five to ninety point five thousand",
            [("seventy point five", 70500), ("ninety point five thousand", 90500)],
        ),
        (
            "eight hundred point five to two point five thousand",
            [("eight hundred point five", 800.5), ("two point five thousand", 2500)],
        ),
    ],
)
def test_finds_spoken_decimals(text: str, expected: list[tuple[str, float]]):
    assert list(numbers(text)) == expected


def summary(*key_points: str, due: str | None = None) -> Summary:
    return Summary(
        overview="Talked about pricing.",
        key_points=list(key_points),
        decisions=[],
        action_items=[ActionItem(owner="Sam", task="Send the quote", due=due)],
    )


SAID = """[00:00:15] Sam: All in, I'm thinking about a hundred and twenty thousand.
[00:00:24] Sam: The build itself, eighty to ninety thousand is what I'm aiming for.
[00:00:33] Them: Seventy for the build is definitely doable."""


def test_numbers_said_in_words_or_digits_are_not_flagged():
    assert unsaid_numbers(summary("$120,000 total, $80,000-$90,000 build, $70 doable."), SAID) == []
    assert unsaid_numbers(summary("$120K total, $80-90K build."), SAID) == []


def test_flags_a_number_worked_out_from_the_ones_said():
    assert unsaid_numbers(summary("$120,000 total: $90,000 build and $30,000 support."), SAID) == [
        "$30,000"
    ]
    assert unsaid_numbers(summary("$80-90k build and $30-40k support."), SAID) == ["$30", "40k"]


def test_timestamps_are_not_something_anyone_said():
    # 30 and 33 appear only in the timestamps.
    assert unsaid_numbers(summary("$33,000 for support."), SAID) == ["$33,000"]


def test_checks_action_items_and_ignores_small_counts():
    assert unsaid_numbers(summary("Two options came up.", due="October 24"), SAID) == ["24"]


@pytest.mark.parametrize(
    ("said", "written"),
    [
        ("seventy dollars", "$70,000"),
        ("seventy thousand dollars", "$70"),
        ("seventy dollars", "$70 million"),
        ("seventy million dollars", "$70,000"),
        ("seventy for the build", "$70k"),
        ("eighty to ninety thousand", "$80"),
        ("eighty to ninety thousand", "$80 million"),
        ("eighty dollars and ninety thousand dollars", "$80k"),
        ("eighty dollars to ninety thousand dollars", "$80k"),
        ("eighty. Ninety thousand dollars", "$80k"),
        ("eighty\nto ninety thousand dollars", "$80k"),
        ("eighty thousand to ninety million", "$80 million"),
        ("eighty thousand and ninety thousand", "$80-90"),
        ("70.0000004 dollars", "$70"),
        ("70 dollars", "$70.0000004"),
    ],
)
def test_requires_the_same_magnitude(said: str, written: str):
    assert unsaid_numbers(summary(written), said) == [part for part, _ in numbers(written)]


@pytest.mark.parametrize(
    ("said", "written"),
    [
        ("seventy dollars", "$70"),
        ("seventy thousand dollars", "$70k"),
        ("70k dollars", "seventy thousand dollars"),
        ("1.5M", "$1,500,000"),
        ("2bn", "two billion"),
        ("eighty to ninety thousand", "$80,000-$90,000"),
        ("$80,000-$90,000", "eighty to ninety thousand"),
        ("$80-90k", "$80,000-$90,000"),
        ("$80,000-$90,000", "$80-90k"),
        ("1.2–1.5M", "$1,200,000-$1,500,000"),
        ("80 thousand to 90 million", "$80k to $90M"),
        ("0.07 million", "$70,000"),
        ("seventy thousand to ninety thousand", "$70,000-90k"),
    ],
)
def test_accepts_explicit_scales_and_local_abbreviated_ranges(said: str, written: str):
    assert unsaid_numbers(summary(written), said) == []


def test_range_scale_does_not_validate_an_unrelated_number():
    said = "Seventy dollars for setup. Eighty to ninety thousand for the build."
    assert unsaid_numbers(summary("$70k setup; $80-90k build."), said) == ["$70k"]


def test_numeric_speaker_labels_are_not_spoken_evidence():
    assert unsaid_numbers(summary("Seventy dollars."), "[00:00:30] Agent 70: Hello.") == ["Seventy"]


@pytest.mark.parametrize(
    ("said", "correct", "invented"),
    [
        ("$100,000-1.5M", "$100,000-$1,500,000", "$100 billion"),
        ("$500-2k", "$500-$2,000", "$500k"),
        ("eight hundred to two thousand", "$800-$2,000", "$800k"),
    ],
)
def test_expanded_range_endpoints_keep_their_magnitude(said: str, correct: str, invented: str):
    assert unsaid_numbers(summary(correct), said) == []
    assert unsaid_numbers(summary(said), correct) == []
    assert unsaid_numbers(summary(invented), said) == [invented]


@pytest.mark.parametrize(
    ("said", "correct", "invented"),
    [
        ("seventy point five hours", "70.5 hours", "705 hours"),
        ("seventy point zero five hours", "70.05 hours", "70.5 hours"),
        ("seventy point five six hours", "70.56 hours", "70.5 hours"),
        ("one point five million dollars", "$1,500,000", "$15 million"),
        ("zero point zero seven million dollars", "$70,000", "$70"),
        ("seventy point five dollars", "$70.5", "$70.5k"),
        ("seventy point five thousand dollars", "$70,500", "$70.5"),
        (
            "seventy point zero zero zero zero zero zero four hours",
            "70.0000004 hours",
            "70 hours",
        ),
        (
            "eight hundred point five to two point five thousand",
            "$800.5-$2,500",
            "$800,500",
        ),
    ],
)
def test_spoken_decimals_require_the_same_magnitude(said: str, correct: str, invented: str):
    assert unsaid_numbers(summary(correct), said) == []
    assert unsaid_numbers(summary(said), correct) == []
    assert unsaid_numbers(summary(invented), said) == [part for part, _ in numbers(invented)]


@pytest.mark.parametrize(
    ("said", "invented"),
    [
        ("seventy point", "70.5"),
        ("point five", "70.5"),
        ("seventy point oh five", "70.05"),
        ("seventy point fifty five", "70.55"),
        ("seventy point five twenty", "70.5"),
        ("seventy point five hundred", "70.5"),
        ("seventy point five 6", "70.5"),
        ("seventy point five point six", "70.5"),
        ("seventy thousand point five", "70000.5"),
        ("seventy. Point five", "70.5"),
        ("seventy, point five", "70.5"),
        ("seventy-point-five", "70.5"),
        ("seventy\npoint five", "70.5"),
        ("seventy point\nfive", "70.5"),
        ("seventy point five, six", "70.56"),
        ("seventy point five-six", "70.56"),
        ("seventy point five and six", "70.56"),
        ("seventy point five [00:00:33] six", "70.56"),
        ("[00:00:00] Sam: seventy point\n[00:00:01] Them: five", "70.5"),
    ],
)
def test_spoken_decimals_do_not_join_unsupported_or_separate_phrases(said: str, invented: str):
    assert float(invented) not in {value for _, value in numbers(said)}
    assert unsaid_numbers(summary(invented), said) == [invented]


@pytest.mark.parametrize("integer", ["seventy", "70"])
@pytest.mark.parametrize("fraction", ["five6", "five oh", "five oh six"])
def test_spoken_decimal_rejects_a_malformed_fraction_prefix(integer: str, fraction: str):
    said = f"{integer} point {fraction} hours"

    assert 70.5 not in {value for _, value in numbers(said)}
    assert unsaid_numbers(summary("70.5 hours"), said) == ["70.5"]


@pytest.mark.parametrize("integer", ["seventy", "70"])
@pytest.mark.parametrize(
    "following",
    [" hours", ", six hours", "\nsix hours", " [00:00:34] six hours", ", oh six hours"],
)
def test_spoken_decimal_can_end_before_a_separate_phrase(integer: str, following: str):
    said = f"{integer} point five{following}"

    assert list(numbers(said))[0] == (f"{integer} point five", 70.5)
    assert unsaid_numbers(summary("70.5 hours; 70.56 hours"), said) == ["70.56"]


def test_decimal_speaker_labels_are_not_spoken_evidence():
    assert unsaid_numbers(summary("70.5 hours"), "[00:00:00] Agent 70.5: Hello.") == ["70.5"]


def test_spoken_decimals_keep_the_small_number_threshold():
    assert unsaid_numbers(summary("9.9 hours, 10.05 hours"), "nine point nine hours") == ["10.05"]
