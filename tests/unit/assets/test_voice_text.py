"""The voiceover script is rewritten the way a person says it, so the voice never guesses."""
from scripts.generation.assets.voice import speech_text


def test_brands_abbreviations_and_times_are_spoken_forms():
    t = speech_text("n8n fixed it at 3 a.m. — the API and AWS are fine.")
    assert t == "n-eight-n fixed it at 3 A M, the A P I and A W S are fine."


def test_money_units_and_percent():
    assert speech_text("OpenAI raised $6.6B, up 40% and 3x faster") == \
        "open A I raised 6.6 billion dollars, up 40 percent and 3 times faster"


def test_paragraphs_kept_and_links_and_markdown_dropped():
    assert speech_text("**Big** news.\n\nRead https://x.com/a now") == "Big news.\n\nRead now"


def test_words_containing_a_key_are_left_alone():
    assert speech_text("AIDS research and Claude AI-first teams") == "AIDS research and Claude AI-first teams"
