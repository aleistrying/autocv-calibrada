"""Student status from dates: an education fact that ends after today means a current student.

Rows H4, H4b and H9-H13 of docs/EDUCATION_RULES.md. H4 (a graduate-certificate student on "currently pursuing a
Bachelor's or Master's") passes only with degree_strictness="aim_high"; under the default "strict" it asks.
cv_extract keeps the graduation date in the evidence quote;
the Profile stores it in `facts.end_date` (backend/app/services/fact_dates.py), and the user can set it by hand.
Synthetic profiles and postings only.
"""

from datetime import UTC, date, datetime

from backend.app.services.jobs import fact_end_date
from ingest.contracts import Requirements
from ml.contracts import FactView, PostingView, ProfileView
from ml.gates import evaluate_gates, gate_education

TODAY = date(2026, 12, 6)
PURSUING = "Currently pursuing a Bachelor's or Master's degree in Computer Science (required)"
GRAD_ONLY = "Working towards a Master's or PhD degree in Computer Science, ML or a related field"
PHD_ONLY = "Currently enrolled in a PhD program"


def profile(*education: tuple[str, str, date | None], strictness: str = "aim_high") -> ProfileView:
    facts = [FactView(id=i + 1, kind="education", value=v, evidence_quote=q, end_date=end)
             for i, (v, q, end) in enumerate(education)]
    return ProfileView(user_id=1, facts=facts, degree_strictness=strictness)


def posting(line: str, need: str = "bachelor") -> PostingView:
    return PostingView(id=1, title="Machine Learning Intern", company="Example Co",
                       requirements=Requirements(education_min=need, evidence={"education_min": line}))


BA = ("bachelor", "Bachelor of Software Development", None)
CERT_DATED = ("diploma", "Ontario Graduate Certificate in Artificial Intelligence", date(2027, 8, 1))
CERT_ENDED = ("diploma", "Ontario Graduate Certificate in Artificial Intelligence", date(2025, 8, 1))
CERT_EXPECTED = ("diploma", "Postgraduate Certificate in Machine Learning, expected 2027", None)


def test_h9_aim_high_a_certificate_with_a_future_end_date_passes_currently_pursuing():
    gate = gate_education(profile(BA, CERT_DATED), posting(PURSUING), TODAY)
    assert gate.status == "PASS", gate.reason
    assert "current student" in gate.reason


def test_h9_strict_the_same_student_is_asked_whether_the_certificate_counts():
    gate = gate_education(profile(BA, CERT_DATED, strictness="strict"), posting(PURSUING), TODAY)
    assert gate.status == "UNKNOWN", gate.reason
    assert "graduate certificate program" in gate.reason  # a student, not "are graduates considered"


def test_h4_aim_high_expected_in_the_quote_counts_the_same_way():
    gate = gate_education(profile(BA, CERT_EXPECTED), posting(PURSUING), TODAY)
    assert gate.status == "PASS", gate.reason


def test_h4_strict_expected_in_the_quote_asks():
    gate = gate_education(profile(BA, CERT_EXPECTED, strictness="strict"), posting(PURSUING), TODAY)
    assert gate.status == "UNKNOWN", gate.reason
    assert "graduate certificate program" in gate.reason


def test_h10_an_end_date_in_the_past_is_a_graduate_not_a_student():
    gate = gate_education(profile(BA, CERT_ENDED), posting(PURSUING), TODAY)
    assert gate.status == "UNKNOWN"
    assert "graduates" in gate.reason


def test_h4b_a_certificate_student_on_a_masters_or_phd_students_line_is_asked():
    gate = gate_education(profile(BA, CERT_DATED), posting(GRAD_ONLY, "master"), TODAY)
    assert gate.status == "UNKNOWN"
    assert "graduate certificate" in gate.reason


def test_h5b_still_fails_for_phd_students_only():
    for strictness in ("strict", "aim_high"):
        gate = gate_education(profile(BA, CERT_DATED, strictness=strictness), posting(PHD_ONLY, "phd"), TODAY)
        assert gate.status == "FAIL"


def test_h11_a_degree_with_a_future_end_date_is_in_progress():
    ba_dated = ("bachelor", "BSc Computer Science", date(2027, 5, 1))
    gate = gate_education(profile(ba_dated), posting("Bachelor's degree required"), TODAY)
    assert gate.status == "UNKNOWN"
    assert "working toward" in gate.reason


def test_h12_evaluate_gates_uses_its_own_now_for_today():
    gates = evaluate_gates(profile(BA, CERT_DATED), posting(PURSUING), datetime(2026, 12, 6, tzinfo=UTC))
    assert next(g for g in gates if g.name == "education").status == "PASS"
    later = evaluate_gates(profile(BA, CERT_DATED), posting(PURSUING), datetime(2027, 9, 1, tzinfo=UTC))
    assert next(g for g in later if g.name == "education").status == "UNKNOWN"


class _Row:
    def __init__(self, kind, quote, end_date=None):
        self.kind, self.evidence_quote, self.end_date = kind, quote, end_date


def test_profile_view_reads_the_end_date_from_the_column_first_then_the_quote():
    assert fact_end_date(_Row("education", "MSc, expected May 2027", date(2027, 9, 1))) == date(2027, 9, 1)
    assert fact_end_date(_Row("education", "MSc Data Science, 2025 - 2027")) == date(2027, 1, 1)
    assert fact_end_date(_Row("education", "Graduate Certificate in AI")) is None


def test_h13_a_year_only_graduation_date_counts_until_the_end_of_that_year():
    """Year-only dates are stored as 1 January (fact_dates convention); "expected 2027" must not lapse in January."""
    cert_2027 = ("diploma", "Ontario Graduate Certificate in Artificial Intelligence", date(2027, 1, 1))
    gate = gate_education(profile(BA, cert_2027), posting(PURSUING), date(2027, 6, 1))
    assert gate.status == "PASS", gate.reason


def test_m8_aim_high_pass_is_shown_lower_like_m1():
    """M8 is a stretch: half education credit and Possible at most, the same as M1."""
    from ml.gates import is_degree_stretch
    from ml.score import cap_label
    from ml.scorers import WeightedScorer

    p, job = profile(BA, CERT_DATED), posting(PURSUING)
    gate = gate_education(p, job, TODAY)
    assert gate.status == "PASS" and is_degree_stretch([gate])
    assert "Shown lower" in gate.reason
    _, _, cats = WeightedScorer(datetime(2026, 12, 6, tzinfo=UTC)).breakdown(p, job, [gate])
    assert cats["education"] == 0.5
    assert cap_label("strong", [gate]) == "possible"
