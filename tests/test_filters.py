import pytest

from pam import filters

FAKE_KEY = "sk-ant-api03-" + "A1b2C3d4E5f6G7h8I9j0" * 3
FAKE_AWS = "AKIA" + "ABCDEFGHIJKLMNOP"  # split so secret scanners don't flag the test


def test_redacts_api_keys_and_tokens():
    text = (
        f"Set ANTHROPIC_API_KEY to {FAKE_KEY} and use ghp_{'x' * 36}.\n"
        f"Also {FAKE_AWS} and password: hunter2hunter2"
    )
    out = filters.redact_secrets(text)
    assert FAKE_KEY not in out
    assert "ghp_" not in out
    assert FAKE_AWS not in out
    assert "hunter2hunter2" not in out
    assert "password: [REDACTED]" in out
    assert out.count(filters.REDACTED) == 4


@pytest.mark.parametrize("text, expected", [
    ("DB_PASSWORD=hunter2hunter2", "DB_PASSWORD=[REDACTED]"),
    ("export PGPASSWORD='hunter2hunter2'", "export PGPASSWORD='[REDACTED]'"),
    ("AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMIK7MDENG", "AWS_SECRET_ACCESS_KEY=[REDACTED]"),
    ('"dbPassword": "hunter2hunter2"', '"dbPassword": "[REDACTED]"'),
    ("DJANGO_SECRET_KEY = abcdefgh12345678", "DJANGO_SECRET_KEY = [REDACTED]"),
    ("postgres://bob:s3cret@db.host:5432/app", "postgres://bob:[REDACTED]@db.host:5432/app"),
    ("redis://:s3cret@cache:6379", "redis://:[REDACTED]@cache:6379"),
    ("postgres://bob:p@ss@db.host/app", "postgres://bob:[REDACTED]@db.host/app"),
])
def test_redacts_prefixed_names_and_url_passwords(text, expected):
    assert filters.redact_secrets(text) == expected


@pytest.mark.parametrize("text", [
    "http://localhost:8765/health",
    "See https://example.com:8080/docs or mail bob@example.com",
    "git clone ssh://git@github.com/a/b.git",
    "max_tokens = 1000000000 and tokenizer: sentencepiece",
])
def test_leaves_links_and_similar_words_alone(text):
    assert filters.redact_secrets(text) == text


def test_leaves_normal_text_alone():
    text = "The token bucket algorithm limits request rates. Passwords should be hashed with argon2."
    assert filters.redact_secrets(text) == text


def test_short_text_is_flagged():
    assert filters.too_short("tiny")
    assert not filters.too_short("word " * 100)


def test_whitespace_is_normalized():
    assert filters.normalize_whitespace("a   b\n\n\n\nc  ") == "a b\n\nc"
