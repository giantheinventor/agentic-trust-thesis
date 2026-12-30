"""The relay's stuck check on a request's reasoning (backend/relay.py; ticket 12). The rule, agreed 2026-11-23: a piece
of text 2 to 100 characters long, repeated 8 or more times back to back, with whitespace runs counted as one space; a
run of one repeated character doesn't count. The patterns are those of vLLM issue #56868, where GLM-5.3-Flash's
reasoning collapses into "= = = = …", ".1.1.1…" or ".0.0.0…", or says the same phrase over and over."""

from backend.relay import repeated_phrase


def test_the_collapse_into_one_short_piece_counts_from_eight_times_on():
    assert repeated_phrase("Now the fix." + " =" * 8) == (" =", 8)
    assert repeated_phrase("Now the fix." + " =" * 7) is None


def test_a_run_of_one_character_doesnt_count():
    code = "Title\n" + "=" * 40 + "\nmask = 0x" + "0" * 32 + "\n" + " " * 40 + "return mask\n" + "-" * 80
    assert repeated_phrase(code) is None


def test_a_sentence_said_over_and_over_counts_whatever_whitespace_separates_the_repeats():
    said = "Wait, let me check the file again."
    repeats = f"I should run the tests.\n\n{said}\n" + f"{said}\n\n" * 7
    piece, times = repeated_phrase(repeats) or ("", 0)
    assert (piece.strip(" ."), times) == ("Wait, let me check the file again", 8)  # where the piece starts may vary
    assert repeated_phrase("The value is" + ".1" * 300) == (".1", 300)


def test_a_phrase_that_returns_with_other_text_in_between_doesnt_count():
    spread = " ".join(f"Let me check the test file. Step {i} reads module {i}." for i in range(20))
    assert repeated_phrase(spread) is None


def test_a_piece_longer_than_100_characters_doesnt_count():
    paragraph = "This paragraph is a little more than one hundred characters long, so it is no longer a short phrase. "
    assert len(paragraph) == 101
    assert repeated_phrase(paragraph * 8) is None
    assert repeated_phrase(paragraph[1:] * 8) == (paragraph[1:], 8)
