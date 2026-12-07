"""Names with lowercase particles ("de los", "y", "ibn") and street numbers with a letter ("221B") are redacted.
Synthetic data only: invented names and addresses.

Found in the backend review of Dec 7 with `python -m ai.redact` on a planted CV: "Name: María de los Ángeles
Pérez" and "221B Baker Street" reached the model text unchanged.
"""

import pytest

from ai.redact import detect_name, redact


@pytest.mark.parametrize("header,expected", [
    ("Name: María de los Ángeles Pérez", ["María", "Ángeles", "Pérez"]),
    ("Lucía Gómez y Fernández", ["Lucía", "Gómez", "Fernández"]),
    ("Omar ibn Khalid", ["Omar", "Khalid"]),
    ("Pieter ter Horst", ["Pieter", "Horst"]),
])
def test_name_with_lowercase_particles_is_detected(header, expected):
    assert detect_name(f"Curriculum Vitae\n{header}\nSkills: Excel, SQL") == expected


def test_name_with_particles_is_removed_from_the_references_too():
    cv = "Curriculum Vitae\nName: María de los Ángeles Pérez\nSkills: Excel\n\nREFERENCES\nAvailable from María Pérez"
    out, counts = redact(cv)
    assert "María" not in out and "Pérez" not in out, out
    assert counts["name"] >= 2


@pytest.mark.parametrize("line", ["221B Baker Street, Toronto", "12A Maple Avenue East"])
def test_street_number_with_a_letter_is_an_address(line):
    out, counts = redact(f"Jane Roe\n{line}\nSkills: SQL")
    assert "Baker" not in out and "Maple" not in out, out
    assert counts["address"] == 1


def test_words_that_only_look_like_particles_stay_in_the_cv():
    cv = "Jane Roe\nSkills: SQL, Excel\n\nEXPERIENCE\nAnalyst at Casa de la Cultura (fictional), 2019 to 2022"
    out, _ = redact(cv)
    assert "Casa de la Cultura" in out
