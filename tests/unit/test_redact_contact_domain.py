"""A bare personal domain on the contact line is removed; a bare domain in running text is kept."""

from ai.redact import redact


def test_bare_domain_on_contact_line_is_removed():
    text = ("Jane Doe\nOttawa, ON | jane@example.org | https://linkedin.com/in/janedoe |\n"
            "https://github.com/jd | janedoe.com\n")
    out = redact(text)
    clean = out[0] if isinstance(out, tuple) else getattr(out, "text", out)
    assert "janedoe.com" not in clean
    assert "Ottawa, ON" in clean


def test_bare_domain_in_running_text_is_kept():
    text = "Jane Doe\nBuilt a scraper for amazon.com and a socket.io chat.\n"
    out = redact(text)
    clean = out[0] if isinstance(out, tuple) else getattr(out, "text", out)
    assert "amazon.com" in clean and "socket.io" in clean
