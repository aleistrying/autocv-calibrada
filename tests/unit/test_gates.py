"""Regression tests for matching eligibility gates."""

from datetime import UTC, datetime, timedelta

import pytest

from ingest.contracts import Requirements
from ml.contracts import GATE_NAMES, FactView, Gate, PostingView, ProfileView
from ml.gates import (
    eligibility,
    evaluate_gates,
    gate_authorization,
    gate_education,
    gate_language,
    gate_licence,
    gate_location,
    gate_posted_window,
    gate_status,
    gate_work_mode,
    user_education_rank,
)


def _profile(facts=None, **kwargs):
    """Build a profile for gate testing."""
    return ProfileView(
        user_id=1,
        facts=facts or [],
        **kwargs,
    )


def _posting(requirements=None, **kwargs):
    """Build a posting for gate testing."""
    return PostingView(
        id=1,
        title="Example Job",
        company="Example Company",
        requirements=requirements or Requirements(),
        **kwargs,
    )


def _facts(kind, values):
    """Build confirmed facts for a profile."""
    return [
        FactView(
            id=i,
            kind=kind,
            value=value,
        )
        for i, value in enumerate(values, start=1)
    ]

# Automated tests for gate functions

#Education rank
@pytest.mark.parametrize(
    "education, fallback, expected",
    [
        (["B.Eng."], None, 2),
        (["BSc"], None, 2),
        (["MBA"], None, 3),
        (["Ph.D."], None, 4),
        (["College Diploma"], None, 1),
        (["diploma", "bachelor"], None, 2),
        (["bachelor", "master"], None, 3),
        (["Unknown", "BSc"], None, 2),
        (["Graduate Certificate"], None, None),
        (["none"], None, 0),
        ([], "B.Eng.", 2),
        ([], "MBA", 3),
        ([], None, None),
        (["Unknown"], "BSc", 2),
        (["bachelor"], "master", 2),
    ],
)
def test_user_education_rank(education, fallback, expected):
    """Recognize qualifications and prioritize confirmed facts."""
    profile = _profile(
        facts=_facts("education", education),
        education_level=fallback,
    )

    assert user_education_rank(profile) == expected

#Education gate
@pytest.mark.parametrize(
    "required, held, equivalent, minimum, years, expected",
    [
        ("bachelor", "B.Eng.", False, 3, 3, "PASS"),
        ("bachelor", "MBA", False, 3, 3, "PASS"),
        ("master", "BSc", False, 5, 10, "FAIL"),
        ("bachelor", "diploma", False, 3, 10, "FAIL"),
        ("bachelor", None, False, 3, 5, "UNKNOWN"),
        ("bachelor", "diploma", True, 3, 5, "UNKNOWN"),
        ("bachelor", "diploma", True, 3, 1, "UNKNOWN"),
        ("bachelor", "diploma", True, 3, None, "UNKNOWN"),
        ("bachelor", "diploma", True, None, 10, "UNKNOWN"),
        ("bachelor", None, True, 3, 10, "UNKNOWN"),
        ("bachelor", "BSc", True, 3, 1, "PASS"),
        ("bachelor", "diploma", None, 3, 10, "FAIL"),
        ("bachelor", "Graduate Certificate", False, 3, 5, "UNKNOWN"),
        ("bachelor", "none", False, 3, 5, "FAIL"),
        ("none", None, False, None, None, "PASS"),
        (None, None, None, None, None, "PASS"),
    ],
)
def test_gate_education(
    required, held, equivalent, minimum, years, expected
):
    """Evaluate education and equivalent experience conservatively."""
    facts = _facts("education", [held]) if held is not None else []

    if years is not None:
        facts.append(
            FactView(
                id=len(facts) + 1,
                kind="experience",
                value="Professional experience",
                years=years,
            )
        )

    quote = f"Required education: {required}." if required else None

    posting = _posting(
        requirements=Requirements(
            education_min=required,
            education_equivalent_experience=equivalent,
            years_experience_min=minimum,
            evidence={"education_min": quote} if quote else {},
        )
    )

    result = gate_education(_profile(facts=facts), posting)

    assert result.name == "education"
    assert result.status == expected
    assert result.posting_quote == quote
    assert result.reason.strip()

# Automated licenses tests

@pytest.mark.parametrize(
    "required, held, expected",
    [
        ([], [], "PASS"),
        (["CPA"], ["CPA"], "PASS"),
        (["CPA"], ["Chartered Professional Accountant"], "PASS"),
        (["P.Eng."], ["Professional Engineer"], "PASS"),
        (["P.Eng."], ["EIT"], "UNKNOWN"),
        (["CPA"], [], "UNKNOWN"),
        (["CPA"], ["EIT"], "UNKNOWN"),
        (["CNO RN"], ["CNO RPN"], "UNKNOWN"),
        (["CNO RN"], ["RN"], "UNKNOWN"),
        (["CNO RN"], ["CNO Registered Nurse"], "PASS"),
        (["OAA Architect"], ["OAA Intern"], "UNKNOWN"),
        (["LSO Lawyer"], ["LSO Paralegal"], "UNKNOWN"),
        (["309A"], ["442A"], "UNKNOWN"),
        (["313A", "G2"], ["313A"], "UNKNOWN"),
        (["313A", "G2"], ["313A Licence", "Gas Technician 2"], "PASS"),
        (["Unknown Licence"], ["Unknown Licence"], "PASS"),
        (["CPA"], ["CPA Candidate"], "UNKNOWN"),
        (["P.Eng."], ["Not a Professional Engineer"], "UNKNOWN"),
        (["CPA"], [""], "UNKNOWN"),
    ],
)
def test_gate_licence(required, held, expected):
    """Match professional licences without assuming missing credentials."""
    profile = _profile(
        facts=_facts("licence", held)
    )

    quote = (
        f"Required licences: {', '.join(required)}."
        if required
        else None
    )

    posting = _posting(
        requirements=Requirements(
            licences_required=required,
            evidence={"licences_required": quote} if quote else {},
        )
    )

    result = gate_licence(profile, posting)

    assert result.name == "licence"
    assert result.status == expected
    assert result.posting_quote == quote
    assert result.reason.strip()


# Automated location tests
@pytest.mark.parametrize(
    "country, mode, city, location, hard, expected",
    [
        ("CA", "remote", None, "Remote (Canada)", True, "PASS"),
        ("CA", "remote", "Ottawa", "Remote (Canada)", True, "PASS"),
        ("CA", "remote", None, "Remote - Canada", True, "PASS"),
        ("CA", "remote", None, "Canada (Remote)", True, "PASS"),
        ("CA", "remote", None, "REMOTE (CANADA)", True, "PASS"),
        ("CA", "remote", None, "Remote   (Canada)", True, "PASS"),
        (None, "remote", None, "Remote", True, "UNKNOWN"),
        ("OTHER", "remote", None, "Remote (USA)", True, "FAIL"),
        ("CA", "remote", None, "Remote", True, "UNKNOWN"),
        ("CA", "remote", None, "Remote - Ontario", True, "PASS"),  # the user's Ottawa is in Ontario
        ("CA", "remote", "Toronto", "Remote - Toronto", True, "UNKNOWN"),
        ("CA", "onsite", "Ottawa", "Ottawa, ON", True, "PASS"),
        ("CA", "onsite", "Toronto", "Toronto, ON", True, "FAIL"),
        ("CA", "onsite", "Toronto", "Toronto, ON", False, "PASS"),
        ("CA", "hybrid", "Ottawa", "Ottawa, ON", True, "PASS"),
        ("CA", "hybrid", "Toronto", "Toronto, ON", True, "FAIL"),
        ("CA", "hybrid", "Toronto", "Toronto, ON", False, "PASS"),
        ("CA", "onsite", None, "Canada", True, "UNKNOWN"),
        (None, "onsite", None, None, True, "UNKNOWN"),
        ("OTHER", "onsite", "New York", "New York, USA", False, "FAIL"),
        ("CA", "onsite", " OTTAWA ", "Ottawa, ON", True, "PASS"),
    ],
)
def test_gate_location(
    country, mode, city, location, hard, expected
):
    """Evaluate geographic restrictions and remote eligibility."""
    profile = _profile(
        locations=["Ottawa, ON"],
        hard_constraints=["location"] if hard else [],
    )

    posting = _posting(
        country=country,
        work_mode=mode,
        city=city,
        location_text=location,
    )

    result = gate_location(profile, posting)

    assert result.name == "location"
    assert result.status == expected
    assert result.posting_quote == location
    assert result.reason.strip()

# Automated work mode tests
@pytest.mark.parametrize(
    "preferred, mode, hard, expected",
    [
        (["remote"], "remote", True, "PASS"),
        (["remote"], "hybrid", True, "FAIL"),
        (["remote"], "hybrid", False, "PASS"),
        (["onsite"], "remote", True, "FAIL"),
        (["onsite"], "remote", False, "PASS"),
        (["hybrid"], "hybrid", True, "PASS"),
        (["remote", "hybrid"], "hybrid", True, "PASS"),
        (["remote", "hybrid"], "onsite", True, "FAIL"),
        (["remote", "hybrid"], "onsite", False, "PASS"),
        ([], "remote", False, "PASS"),
        ([], "onsite", False, "PASS"),
        ([], "hybrid", False, "PASS"),
        (["remote"], "unknown", True, "UNKNOWN"),
        (["remote"], "unknown", False, "UNKNOWN"),
        ([], "unknown", False, "PASS"),  # no work-mode preference: any mode is fine
    ],
)
def test_gate_work_mode(preferred, mode, hard, expected):
    """Distinguish hard constraints from flexible preferences."""
    profile = _profile(
        work_modes=preferred,
        hard_constraints=["work_mode"] if hard else [],
    )

    quote = (
        f"Work arrangement: {mode}."
        if mode != "unknown"
        else None
    )

    posting = _posting(
        work_mode=mode,
        requirements=Requirements(
            evidence={"work_mode": quote} if quote else {},
        ),
    )

    result = gate_work_mode(profile, posting)

    assert result.name == "work_mode"
    assert result.status == expected
    assert result.posting_quote == quote
    assert result.reason.strip()

# Automated language tests
@pytest.mark.parametrize(
    "required, preferred, languages, expected",
    [
        ([], [], [], "PASS"),
        ([], ["french"], [], "PASS"),
        ([], ["french"], [("french", 0)], "PASS"),
        ([], ["french"], [("french", 1)], "PASS"),
        (["french"], [], [], "UNKNOWN"),
        (["french"], [], [("french", None)], "UNKNOWN"),
        (["french"], [], [("french", 0)], "FAIL"),
        (["french"], [], [("french", 1)], "FAIL"),
        (["french"], [], [("french", 2)], "PASS"),
        (["french"], [], [("french", 3)], "PASS"),
        (["french"], [], [("french", 4)], "UNKNOWN"),
        (["french"], [], [("french", -1)], "UNKNOWN"),
        (["French"], [], [("FRENCH", 2)], "PASS"),
        ([" french "], [], [(" French ", 3)], "PASS"),
        (["english", "french"], [], [
            ("english", 3), ("french", 2)
        ], "PASS"),
        (["english", "french"], [], [
            ("english", 3)
        ], "UNKNOWN"),
        (["english", "french"], [], [
            ("english", 3), ("french", 1)
        ], "FAIL"),
        (["english", "french"], [], [
            ("english", None), ("french", 1)
        ], "FAIL"),
        (["french"], [], [
            ("french", 2), ("french", None)
        ], "PASS"),
        (["french"], [], [
            ("french", None), ("french", 2)
        ], "PASS"),
        (["french"], [], [
            ("french", 1), ("french", 3)
        ], "PASS"),
        (["french"], [], [("english", 3)], "UNKNOWN"),
        (["english"], ["french"], [("english", 3)], "PASS"),
        (["english"], ["french"], [
            ("english", 3), ("french", 1)
        ], "PASS"),
    ],
)
def test_gate_language(required, preferred, languages, expected):
    """Evaluate required languages and preserve unknown proficiency."""
    facts = [
        FactView(
            id=i,
            kind="language",
            value=language,
            level=level,
        )
        for i, (language, level) in enumerate(languages, start=1)
    ]

    profile = _profile(facts=facts)

    quote = (
        f"Required languages: {', '.join(required)}."
        if required
        else None
    )

    posting = _posting(
        requirements=Requirements(
            languages_required=required,
            languages_preferred=preferred,
            evidence={"languages_required": quote} if quote else {},
        )
    )

    result = gate_language(profile, posting)

    assert result.name == "language"
    assert result.status == expected
    assert result.posting_quote == quote
    assert result.reason.strip()

# Automated authorization tests

# Build the constraints for authorization gate testing
CITIZEN_REQUIREMENT = "Must be a Canadian citizen"
WORK_REQUIREMENT = "Must be authorized to work in Canada"
CLEARANCE_REQUIREMENT = (
    "Must be eligible for a Government of Canada "
    "Secret security clearance"
)

# Build the tests
@pytest.mark.parametrize(
    "requirement, authorizations, expected",
    [
        (None, [], "PASS"),
        (None, ["Permanent resident of Canada"], "PASS"),
        (CITIZEN_REQUIREMENT, ["Canadian citizen"], "PASS"),
        (CITIZEN_REQUIREMENT, ["Citizen of Canada"], "PASS"),
        (CITIZEN_REQUIREMENT, ["CANADIAN CITIZEN."], "PASS"),
        (CITIZEN_REQUIREMENT, [
            "Permanent resident of Canada"
        ], "UNKNOWN"),
        (CITIZEN_REQUIREMENT, ["Work permit"], "UNKNOWN"),
        (CITIZEN_REQUIREMENT, [], "UNKNOWN"),
        (CITIZEN_REQUIREMENT, ["Not a Canadian citizen"], "FAIL"),
        (CITIZEN_REQUIREMENT, [
            "Canadian citizen",
            "Not a Canadian citizen",
        ], "UNKNOWN"),
        (CITIZEN_REQUIREMENT, ["US citizen"], "UNKNOWN"),
        (WORK_REQUIREMENT, ["Canadian citizen"], "PASS"),
        (WORK_REQUIREMENT, [
            "Permanent resident of Canada"
        ], "PASS"),
        (WORK_REQUIREMENT, [
            "Authorized to work in Canada"
        ], "PASS"),
        (WORK_REQUIREMENT, [
            "Legally authorized to work in Canada"
        ], "PASS"),
        (WORK_REQUIREMENT, [
            "Not authorized to work in Canada"
        ], "FAIL"),
        (WORK_REQUIREMENT, [
            "Not eligible to work in Canada"
        ], "FAIL"),
        (WORK_REQUIREMENT, ["Work permit"], "UNKNOWN"),
        (WORK_REQUIREMENT, ["Student permit"], "UNKNOWN"),
        (WORK_REQUIREMENT, [], "UNKNOWN"),
        (WORK_REQUIREMENT, ["Unknown status"], "UNKNOWN"),
        (WORK_REQUIREMENT, [
            "Authorized to work in Canada",
            "Not authorized to work in Canada",
        ], "UNKNOWN"),
        (CLEARANCE_REQUIREMENT, [
            "Permanent resident of Canada"
        ], "UNKNOWN"),
        (CLEARANCE_REQUIREMENT, ["Canadian citizen"], "UNKNOWN"),
        (CLEARANCE_REQUIREMENT, [
            "Secret security clearance"
        ], "UNKNOWN"),
        (CLEARANCE_REQUIREMENT, [], "UNKNOWN"),
        ("Must not require sponsorship", [
            "Work permit"
        ], "UNKNOWN"),
        ("Canadian citizen or permanent resident", [
            "Permanent resident of Canada"
        ], "UNKNOWN"),
        ("Must hold a valid work permit", [
            "Canadian citizen"
        ], "UNKNOWN"),
        ("", [], "PASS"),
    ],
)
def test_gate_authorization(requirement, authorizations, expected):
    """Evaluate authorization without inferring legal eligibility."""
    profile = _profile(
        facts=_facts("authorization", authorizations)
    )

    posting = _posting(
        requirements=Requirements(
            work_authorization_text=requirement,
            evidence={
                "work_authorization_text": requirement
            } if requirement else {},
        )
    )

    result = gate_authorization(profile, posting)

    assert result.name == "authorization"
    assert result.status == expected
    assert result.posting_quote == (requirement or None)
    assert result.reason.strip()


# Combined eligibility and posting lifecycle tests

REFERENCE_NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    "statuses, expected",
    [
        (["PASS"] * 8, "PASS"),
        (["UNKNOWN"] + ["PASS"] * 7, "UNKNOWN"),
        (["FAIL"] + ["PASS"] * 7, "FAIL"),
        (["UNKNOWN", "FAIL"] + ["PASS"] * 6, "FAIL"),
        (["FAIL", "UNKNOWN"] + ["PASS"] * 6, "FAIL"),
        (["UNKNOWN"] * 8, "UNKNOWN"),
        (["FAIL"] * 8, "FAIL"),
        (["PASS"] * 7 + ["UNKNOWN"], "UNKNOWN"),
        (["PASS"] * 7 + ["FAIL"], "FAIL"),
    ],
)
def test_eligibility(statuses, expected):
    """Apply FAIL > UNKNOWN > PASS precedence."""
    gates = [
        Gate(
            name=name,
            status=status,
            reason="Synthetic test case.",
        )
        for name, status in zip(GATE_NAMES[: len(statuses)], statuses, strict=True)
    ]

    assert eligibility(gates) == expected


def test_deadline_today_is_open_through_the_end_of_the_day():
    """A deadline dated today stays open even when its stored time of day (midnight) is already behind us."""
    late = datetime(2026, 12, 9, 23, 30, tzinfo=UTC)
    midnight = datetime(2026, 12, 9, 0, 0, tzinfo=UTC)
    assert gate_status(_posting(deadline=midnight), late).status == "PASS"
    assert gate_status(_posting(deadline=midnight.replace(tzinfo=None)), late).status == "PASS"
    assert gate_status(_posting(deadline=midnight - timedelta(days=1)), late).status == "FAIL"


@pytest.mark.parametrize(
    "status, deadline, expected",
    [
        ("active", None, "PASS"),
        ("gone", None, "FAIL"),
        ("active", REFERENCE_NOW + timedelta(days=1), "PASS"),
        ("active", REFERENCE_NOW - timedelta(days=1), "FAIL"),
        ("active", REFERENCE_NOW, "PASS"),
        ("gone", REFERENCE_NOW + timedelta(days=1), "FAIL"),
        (
            "active",
            (REFERENCE_NOW - timedelta(days=1)).replace(tzinfo=None),
            "FAIL",
        ),
        (
            "active",
            (REFERENCE_NOW + timedelta(days=1)).replace(tzinfo=None),
            "PASS",
        ),
    ],
)
def test_gate_status(status, deadline, expected):
    """Exclude closed and expired postings."""
    posting = _posting(
        status=status,
        deadline=deadline,
    )

    result = gate_status(posting, REFERENCE_NOW)

    assert result.name == "status"
    assert result.status == expected
    assert result.reason.strip()


@pytest.mark.parametrize(
    "published_at, window, expected",
    [
        (None, 30, "UNKNOWN"),
        (REFERENCE_NOW, 30, "PASS"),
        (REFERENCE_NOW - timedelta(days=1), 30, "PASS"),
        (REFERENCE_NOW - timedelta(days=29), 30, "PASS"),
        (REFERENCE_NOW - timedelta(days=30), 30, "PASS"),
        # Older than the window but still active: PASS (old but open is not a FAIL; see ml/gates.py).
        (REFERENCE_NOW - timedelta(days=31), 30, "PASS"),
        (REFERENCE_NOW - timedelta(days=7), 7, "PASS"),
        (REFERENCE_NOW - timedelta(days=8), 7, "PASS"),
        (
            (REFERENCE_NOW - timedelta(days=5)).replace(tzinfo=None),
            30,
            "PASS",
        ),
        (
            (REFERENCE_NOW - timedelta(days=31)).replace(tzinfo=None),
            30,
            "PASS",
        ),
    ],
)
def test_gate_posted_window(published_at, window, expected):
    """Respect the candidate's posting-age window."""
    profile = _profile(posted_within_days=window)
    posting = _posting(published_at=published_at)

    result = gate_posted_window(
        profile,
        posting,
        REFERENCE_NOW,
    )

    assert result.name == "posted_window"
    assert result.status == expected
    assert result.reason.strip()


@pytest.mark.parametrize(
    "country, mode, required_licences, status, expected",
    [
        ("CA", "onsite", [], "active", "PASS"),
        ("CA", "remote", [], "active", "PASS"),
        ("CA", "onsite", ["CPA"], "active", "UNKNOWN"),
        ("CA", "onsite", ["CPA"], "gone", "FAIL"),
        ("OTHER", "onsite", [], "active", "FAIL"),
        (None, "onsite", [], "active", "UNKNOWN"),
        ("CA", "unknown", [], "active", "UNKNOWN"),
        ("CA", "onsite", [], "gone", "FAIL"),
    ],
)
def test_evaluate_gates(
    country, mode, required_licences, status, expected
):
    """Evaluate every gate and aggregate eligibility."""
    profile = _profile(
        locations=["Ottawa, ON"],
        hard_constraints=["location"],
        work_modes=["onsite", "remote"],
        posted_within_days=30,
    )

    location = (
        "Remote (Canada)"
        if mode == "remote"
        else "Ottawa, ON"
    )

    posting = _posting(
        country=country,
        city="Ottawa",
        location_text=location,
        work_mode=mode,
        published_at=REFERENCE_NOW - timedelta(days=2),
        status=status,
        requirements=Requirements(
            licences_required=required_licences,
        ),
    )

    gates = evaluate_gates(
        profile,
        posting,
        now=REFERENCE_NOW,
    )

    assert len(gates) == len(GATE_NAMES)
    assert {gate.name for gate in gates} == set(GATE_NAMES)
    assert all(gate.reason.strip() for gate in gates)
    assert eligibility(gates) == expected
