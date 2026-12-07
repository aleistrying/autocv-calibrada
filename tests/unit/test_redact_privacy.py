"""Privacy check for `ai.redact`: every CV here is synthetic (invented names, 555 numbers, example.com).

Each gap the first redactor had gets a test: the person's name, scheme-less profile links, international
phones, date of birth, SIN/SSN-like numbers and social handles. The last tests make sure the redactor does
not over-reach: a first name that is also a skill or a company ("Sage", "Jordan", "Grace") stays in the job
history, and the city, titles, companies, skills and dates the matcher needs are kept.
"""

import pytest

from ai.redact import detect_name, redact

CV_JORDAN = """Jordan Blake, MSW, RSW
Mental Health Therapist | Toronto, ON
jordan.blake@example.com | (416) 555-0138 | github.com/jblake-demo

SUMMARY
Therapist with 6 years of experience. Jordan Blake leads group sessions.

EXPERIENCE
Volunteer Counsellor, Jordan River Foundation (fictional), Toronto - 2018 to 2020
- Ran weekly groups for 12 clients.
"""


def test_name_on_the_first_line_is_removed_everywhere_but_credentials_stay():
    out, counts = redact(CV_JORDAN)
    assert "Blake" not in out
    assert "MSW, RSW" in out  # a licence is a matching signal, not PII
    assert counts["name"] >= 2  # header + the full name in the summary


def test_first_name_that_is_also_a_company_survives_in_job_history():
    out, _ = redact(CV_JORDAN)
    assert "Jordan River Foundation" in out


def test_all_caps_name_is_detected():
    cv = "JORDAN BLAKE\nData Analyst | Ottawa, ON\n\nSKILLS\nSQL, Python\n\nSigned, Jordan Blake"
    out, counts = redact(cv)
    assert "JORDAN" not in out and "BLAKE" not in out and "Jordan Blake" not in out
    assert counts["name"] == 2
    assert "Data Analyst | Ottawa, ON" in out and "SQL, Python" in out


def test_name_label_in_the_header():
    cv = "CURRICULUM VITAE\nName: Priya Nair\nCity: Hamilton, ON\n\nEXPERIENCE\nFamily Physician, 2015 to present"
    assert detect_name(cv) == ["Priya", "Nair"]
    out, _ = redact(cv)
    assert "Priya" not in out and "Nair" not in out
    assert "Hamilton, ON" in out and "Family Physician" in out


def test_name_in_an_email_signature_line_is_removed():
    cv = ("Grace Okafor, RN\nRegistered Nurse | Winnipeg, MB\n\nEXPERIENCE\nNurse, Grace Hospital (fictional)\n\n"
          "Kind regards,\nGrace\n\nThanks, G. Okafor\n-- Ms. Okafor")
    out, _ = redact(cv)
    assert "Okafor" not in out
    assert "Grace Hospital" in out  # the employer keeps its name
    assert "Kind regards,\n[NAME]" in out  # the bare first name after a sign-off is a signature


def test_hyphenated_and_accented_names():
    cv = ("Marie-Claire Dubois-Tremblay\nAnalyste | Montréal, QC\n\nEXPERIENCE\n"
          "Analyst, Example Co., 2019 to 2024. Reviewed by Marie-Claire Dubois-Tremblay.\n\n"
          "José Álvarez Núñez is a reference.")
    assert detect_name(cv) == ["Marie-Claire", "Dubois-Tremblay"]
    out, _ = redact(cv)
    assert "Marie-Claire" not in out and "Dubois-Tremblay" not in out
    assert "Montréal, QC" in out
    accented = "JOSÉ ÁLVAREZ NÚÑEZ\nDeveloper | Calgary, AB\n\nSKILLS\nGo\n\nRegards, José Álvarez Núñez"
    out, counts = redact(accented)
    assert "Álvarez" not in out and "ÁLVAREZ" not in out and counts["name"] == 2


def test_sage_the_person_and_sage_the_software():
    cv = ("Sage Miller\nBookkeeper | Halifax, NS\n\nEXPERIENCE\nBookkeeper, Sage Accounting Partners (fictional), "
          "2020 to present\n- Closed the books monthly in Sage 50 and QuickBooks.\n\nSKILLS\nSage 50, Excel")
    out, counts = redact(cv)
    assert "Miller" not in out
    assert out.count("Sage") == 3  # company, software in a bullet, software in skills
    assert counts["name"] == 1


def test_a_job_title_on_the_first_line_is_not_taken_for_a_name():
    cv = "Data Analyst\nOttawa, ON\n\nSKILLS\nSQL\n\nEXPERIENCE\nData Analyst, Example Co."
    assert detect_name(cv) == []
    out, counts = redact(cv)
    assert out.count("Data Analyst") == 2 and counts["name"] == 0


def test_json_text_is_not_taken_for_a_name():
    assert detect_name('{"facts": [{"kind": "skill", "value": "sql"}]}') == []


@pytest.mark.parametrize("link", [
    "github.com/jblake-demo", "www.github.com/jblake-demo", "gitlab.com/jblake", "behance.net/jblake",
    "dribbble.com/jblake", "jblake-demo.github.io", "jordanblake.dev", "portfolio.jordanblake.me/work",
    "twitter.com/jblake", "x.com/jblake", "medium.com/@jblake", "kaggle.com/jblake", "stackoverflow.com/users/123",
    "instagram.com/jblake", "linkedin.com/in/jblake", "ca.linkedin.com/in/jblake", "https://example.org/me",
])
def test_scheme_less_profile_links_are_removed(link):
    out, counts = redact(f"Links: {link} | SQL")
    assert link not in out and "jblake" not in out and counts["url"] == 1
    assert out.endswith("| SQL")


def test_skill_names_that_look_like_domains_are_kept():
    out, counts = redact("SKILLS\nNode.js, Vue.js, ASP.NET, Socket.io, Next.js, Amazon.com marketplace")
    assert counts["url"] == 0 and "Socket.io" in out and "Amazon.com" in out


def test_labelled_portfolio_and_handles():
    out, counts = redact("Portfolio: jordanblake.art\nTwitter: @jblake_demo | GitHub: jblake-demo\nKnows C# and F#.")
    assert "jordanblake.art" not in out and "jblake_demo" not in out and "jblake-demo" not in out
    assert counts["handle"] >= 2 and "C# and F#" in out


@pytest.mark.parametrize("phone", [
    "+44 20 7946 0958", "+34 612 345 678", "+91 98765 43210", "+507 6123-4567", "(+52) 55 1234 5678",
    "+33 6 12 34 56 78", "0044 20 7946 0958", "+1 (416) 555-0199",
])
def test_international_phones_are_removed(phone):
    out, counts = redact(f"Contact: {phone} | Toronto, ON")
    assert counts["phone"] == 1, out
    assert not any(ch.isdigit() for ch in out), out


def test_labelled_local_phone_is_removed():
    out, counts = redact("Mobile: 07700 900123\nSQL")
    assert "07700" not in out and counts["phone"] == 1


def test_year_ranges_and_numbers_are_not_phones():
    text = "Data Analyst, 2019 - 2021 - 2023. Cut costs by 1,250,000 CAD. Managed 120 staff across 14 sites."
    out, counts = redact(text)
    assert out == text and counts["phone"] == 0 and counts["id_number"] == 0


@pytest.mark.parametrize("line", [
    "Date of Birth: 12/03/1990", "DOB: 1990-03-12", "Born: March 12, 1990", "Born 12 March 1990",
    "Birth date: 12 Mar 1990", "Date of birth 03.12.1990", "Age: 34",
])
def test_date_of_birth_is_removed(line):
    out, counts = redact(f"{line}\nSKILLS\nSQL")
    assert counts["dob"] == 1, out
    assert "1990" not in out and "34" not in out
    assert out.endswith("SKILLS\nSQL")


def test_work_dates_are_not_birth_dates():
    text = "Data Analyst, March 2019 to June 2024. Certified 2021-05-12."
    out, counts = redact(text)
    assert out == text and counts["dob"] == 0


@pytest.mark.parametrize("line", [
    "SIN: 046 454 286", "SIN 046-454-286", "Social Insurance Number: 046454286", "SSN: 123-45-6789",
    "123-45-6789", "046 454 286", "Passport No: AB1234567",
])
def test_sin_and_ssn_like_numbers_are_removed(line):
    out, counts = redact(f"{line}\nSQL")
    assert counts["id_number"] == 1, out
    assert not any(ch.isdigit() for ch in out), out


def test_street_is_dropped_but_city_and_province_stay():
    out, counts = redact("Ana Demo\nData Analyst | Ottawa, ON\n123 Example Street, Apt 4B, Ottawa, ON K1A 0B1\n"
                         "P.O. Box 77, Ottawa, ON")
    assert "123 Example" not in out and "4B" not in out and "K1A" not in out and "Box 77" not in out
    assert out.count("Ottawa, ON") == 3


def test_counts_keep_the_old_keys_and_add_new_ones():
    _, counts = redact("SQL")
    assert set(counts) >= {"email", "url", "phone", "address", "postal_code", "name", "dob", "id_number", "handle"}
    assert all(v == 0 for v in counts.values())


def test_matching_content_survives_a_full_synthetic_cv():
    cv = ("JORDAN A. BLAKE\nData Engineer | Vancouver, BC\njordan@example.com · +1 604 555 0101 · "
          "github.com/jab-demo · jordanblake.dev\nDOB: 1991-04-02 · SIN 046 454 286\n\nEXPERIENCE\n"
          "Data Engineer, Example Cloud Inc. (fictional), Vancouver - 2019 to present\n"
          "- Built Spark and Airflow pipelines on AWS for 5 years.\n\nEDUCATION\nBSc Computer Science, 2018\n\n"
          "SKILLS\nPython, SQL, Spark, Airflow, AWS, Docker\n")
    out, counts = redact(cv)
    for kept in ["Data Engineer | Vancouver, BC", "Example Cloud Inc.", "2019 to present", "Spark and Airflow",
                 "BSc Computer Science, 2018", "Python, SQL, Spark, Airflow, AWS, Docker"]:
        assert kept in out, kept
    for gone in ["BLAKE", "jordan@", "604", "jab-demo", "jordanblake.dev", "1991", "046"]:
        assert gone not in out, gone
    assert counts["name"] == 1 and counts["dob"] == 1 and counts["id_number"] == 1
