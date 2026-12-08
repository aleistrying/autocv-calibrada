"""Rules for the leaks the X23 bench found (docs/EXPERIMENTS.md "X23 follow-up"). Every example here is new
synthetic text, not a line from the bench set, plus the things each rule must leave alone."""

import pytest

from ai.redact import redact


def test_referee_names_are_removed_but_not_their_employer_elsewhere():
    cv = ("Ana Demo\nData Analyst | Ottawa, ON\n\nEXPERIENCE\nAnalyst, Northgate Foods (fictional), 2020 to 2024\n\n"
          "REFERENCES\nDr. Helen Marsh, Director, Northgate Foods (fictional) - (613) 555-0177\n"
          "Tomás Ibarra Soto | Team Lead | tomas@example.org\nNorthgate Foods, HR office\n")
    out, _ = redact(cv)
    assert "Helen" not in out and "Marsh" not in out and "Tomás" not in out and "Ibarra Soto" not in out
    assert out.count("Northgate Foods") == 3  # a company line under References is not taken for a person


def test_references_on_request_and_sections_after_references_are_untouched():
    cv = "Ana Demo\nAnalyst\n\nREFERENCES\nAvailable upon request.\n\nSKILLS\nSQL, Power BI, Victoria Park Data"
    out, _ = redact(cv)
    assert "Available upon request." in out and "SQL, Power BI, Victoria Park Data" in out


@pytest.mark.parametrize("line", ["Calle Mayor 14, Madrid", "Avenida Insurgentes Sur 1602, CDMX",
                                  "Paseo de la Reforma 222", "14 rue de la Gauchetière Ouest, Montréal, QC",
                                  "3150 chemin de la Côte-Sainte-Catherine, Montréal"])
def test_street_first_addresses(line):
    out, counts = redact(f"{line}\nSKILLS\nSQL")
    assert counts["address"] == 1, out
    assert not any(ch.isdigit() for ch in out.split("\n")[0]), out


def test_street_words_inside_job_history_are_kept():
    text = ("Barista, Café Rue Saint-Denis (fictional), Montréal - 2019 to 2021\n"
            "Designed the Boulevard dashboard in 2022 for 30 stores.\nCamino Logistics, 2018")
    out, counts = redact(text)
    assert out == text and counts["address"] == 0


@pytest.mark.parametrize("link", ["portfolio.lenadiaz.com", "resume.kofimensah.ca/2026", "blog.ilyasorel.net"])
def test_personal_subdomains_on_any_ending(link):
    out, counts = redact(f"Links: {link} | SQL")
    assert link not in out and counts["url"] == 1


def test_skill_and_company_domains_are_still_kept():
    text = "SKILLS\nSocket.io, Node.js, Vue.js, ASP.NET, Amazon.com marketplace, Shopify.com, Mailchimp.com"
    out, counts = redact(text)
    assert out == text and counts["url"] == 0


@pytest.mark.parametrize("line", ["Né le 3 février 1992", "Née le 14 août 1988", "Date de naissance : 01/02/1990",
                                  "Fecha de nacimiento: 9 de mayo de 1995", "Nacida el 22/11/1993"])
def test_french_and_spanish_birth_dates(line):
    out, counts = redact(f"{line}\nSKILLS\nSQL")
    assert counts["dob"] == 1, out
    assert not any(ch.isdigit() for ch in out), out


def test_french_work_dates_are_not_birth_dates():
    text = "Analyste, mars 2019 à juin 2024. Formation en mai 2021."
    out, counts = redact(text)
    assert out == text and counts["dob"] == 0


@pytest.mark.parametrize("phone", ["07911 123456", "020 7946 0018", "0161 496 0453"])
def test_unlabelled_uk_local_numbers(phone):
    out, counts = redact(f"Referee: {phone}")
    assert counts["phone"] == 1 and not any(ch.isdigit() for ch in out), out


def test_numbers_that_are_not_uk_phones_are_kept():
    text = "Cut costs by 2,500,000 CAD over 0.5 years; ISO 27001; order 0042; 2019 - 2024."
    out, counts = redact(text)
    assert counts["phone"] == 0 and "27001" in out and "0042" in out


def test_last_first_with_particles_in_the_body():
    cv = ("Lucía de la Fuente\nAnalyst | Toronto, ON\n\nEXPERIENCE\nNamed on the award list as \"de la Fuente, "
          "Lucía\" in 2023.\n")
    out, _ = redact(cv)
    assert "Fuente" not in out and "Lucía" not in out


def test_sign_off_names_without_a_detected_header_name():
    cv = ("CLINICAL NURSE EDUCATOR\nRegina Oduya\nRegina, SK\n\nDear Hiring Manager,\nI apply.\n\nKind regards,\n"
          "Regina Oduya\n\nSKILLS\nTriage, Epic charting")
    out, counts = redact(cv)
    assert "Oduya" not in out and counts["name"] == 2  # the sign-off and, through it, the header below the title
    assert "Regina, SK" in out  # a city that shares the first name stays


def test_first_name_only_sign_off_keeps_the_city():
    out, _ = redact("ACCOUNTANT\nVictoria, BC\n\nThanks, Victoria\n")
    assert out == "ACCOUNTANT\nVictoria, BC\n\nThanks, [NAME]\n"


def test_signoff_words_that_start_a_company_line_are_kept():
    text = "EXPERIENCE\nBest Buy, Toronto\nCheers Bakery - Halifax\nThanks to Docker, builds got faster."
    out, counts = redact(text)
    assert out == text and counts["name"] == 0
