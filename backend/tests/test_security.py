import pytest

from app.security import (
    InvalidEmail,
    hash_token,
    new_token,
    normalize_email,
    same_secret,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("anna@example.com", "anna@example.com"),
        ("Anna@Example.COM", "anna@example.com"),
        ("  anna@example.com  ", "anna@example.com"),
        ("\tAnna@Example.com\n", "anna@example.com"),
        ("anna.o+bar@sub.example.se", "anna.o+bar@sub.example.se"),
    ],
)
def test_normalize_email_trims_and_lowercases(raw, expected):
    assert normalize_email(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "anna",
        "anna@",
        "@example.com",
        "anna@example",  # no dot in the domain
        "an na@example.com",  # space inside
        "anna@@example.com",
        "a@b@example.com",
        "x" * 250 + "@example.com",  # longer than any real address
    ],
)
def test_normalize_email_rejects_things_that_are_not_emails(raw):
    with pytest.raises(InvalidEmail):
        normalize_email(raw)


def test_different_spellings_of_one_address_normalize_to_the_same_value():
    assert normalize_email("Anna@X.se ") == normalize_email(" anna@x.SE")


def test_tokens_are_long_and_never_repeat():
    tokens = {new_token() for _ in range(200)}
    assert len(tokens) == 200
    assert all(len(token) >= 40 for token in tokens)  # 32 random bytes = 43 characters


def test_hash_is_64_hex_characters_and_not_the_token():
    token = new_token()
    hashed = hash_token(token)
    assert len(hashed) == 64
    int(hashed, 16)  # raises if it is not hexadecimal
    assert token not in hashed
    assert hash_token(token) == hashed  # same input, same hash
    assert hash_token(token + "x") != hashed


def test_same_secret_compares_exactly():
    assert same_secret("abc", "abc")
    assert not same_secret("abc", "abd")
    assert not same_secret("abc", "abcd")
    assert not same_secret("", "abc")
