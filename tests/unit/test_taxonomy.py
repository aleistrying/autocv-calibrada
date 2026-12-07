import pytest

from ml import taxonomy
from ml.taxonomy import (
    canonical_set,
    canonicalize,
    category_of,
    find_skills,
)


# Validate taxonomy size and structure
def test_taxonomy_size():
    aliases, categories = taxonomy._load()

    assert len(categories) >= 300
    assert len(aliases) >= len(categories)

# Validate categories
def test_taxonomy_categories():
    _, categories = taxonomy._load()

    expected_categories = {
        "software",
        "data",
        "cybersecurity",
        "mechanical",
        "architecture",
        "insurance",
        "legal",
        "nursing",
        "accounting",
        "trades",
        "general",
    }

    assert set(categories.values()) == expected_categories

# Validate canonicalization and aliases
@pytest.mark.parametrize(
    "skill, expected",
    [
        ("  Power   BI  ", "power bi"),
        ("PYTHON", "python"),
        ("CPP", "c++"),
        ("CSharp", "c#"),
        ("dotnet", ".net"),
        ("R", "r"),
        ("CICD", "ci/cd"),
        ("REST API", "rest apis"),
        ("Postgres", "postgresql"),
        ("MySQL", "mysql"),
        ("TSQL", "t-sql"),
        ("Unknown Skill", "unknown skill"),
    ],
)
def test_canonicalize(skill, expected):
    assert canonicalize(skill) == expected

# Validate skill extraction
@pytest.mark.parametrize(
    "text, expected",
    [
        (
            "Experience in Python, SQL, Power BI, Excel and machine learning.",
            ["python", "sql", "power bi", "excel", "machine learning"],
        ),
        (
            "Experience in C++, C#, .NET, R, Java and JavaScript.",
            ["c++", "c#", ".net", "r", "java", "javascript"],
        ),
        ("I go to the office every day.", []),
        ("The equipment has signs of rust.", []),
        ("She provided a swift response.", []),
        ("Experience in R&D projects.", []),
        ("Experience in ASP.NET development.", ["asp.net"]),
        ("Experience in JavaScript development.", ["javascript"]),
        ("Experience in CNC machine operation.", ["cnc operation"]),
        (
            "Experience in PostgreSQL database administration.",
            ["postgresql"],
        ),
        ("Experience in Python, Python and Python.", ["python"]),
        ("Experience in Power   BI.", ["power bi"]),
        (
            "Experience in Go, Rust, Swift and Ruby.",
            ["go", "rust", "swift", "ruby"],
        ),
        (
            "Python, CNC machine operation, SQL, Python",
            ["python", "cnc operation", "sql"],
        ),
        (
            "Experience in CNC programming and CNC machine operation.",
            ["cnc programming", "cnc operation"],
        ),
        ("", []),
        ("   ", []),
    ],
)
def test_find_skills(text, expected):
    assert find_skills(text) == expected

# Validate canonical_set() and category_of()
def test_canonical_set():
    skills = [
        "Python",
        "PYTHON",
        "py",
        "SQL",
        " ",
        "",
    ]

    assert canonical_set(skills) == {"python", "sql"}

@pytest.mark.parametrize(
    "skill, expected",
    [
        ("Python", "software"),
        ("Power BI", "data"),
        ("Splunk", "cybersecurity"),
        ("SolidWorks", "mechanical"),
        ("Revit", "architecture"),
        ("QuickBooks", "accounting"),
        ("CPR", "nursing"),
        ("Unknown Skill", None),
    ],
)
def test_category_of(skill, expected):
    assert category_of(skill) == expected

# Validate automatic collision detection
def test_alias_collision_raises_error(tmp_path, monkeypatch):
    csv_path = tmp_path / "skills.csv"

    csv_path.write_text(
        "canonical,aliases,category\n"
        "ci/cd,cicd,software\n"
        "rest apis,cicd,software\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(taxonomy, "TAXONOMY_CSV", csv_path)
    taxonomy._load.cache_clear()
    taxonomy._patterns.cache_clear()

    try:
        with pytest.raises(ValueError, match="Taxonomy alias collision"):
            taxonomy._load()
    finally:
        taxonomy._load.cache_clear()
        taxonomy._patterns.cache_clear()

# QA review (Dec 7): everyday words were read as skills, and common skills were missing.
@pytest.mark.parametrize(
    "text, expected",
    [
        ("You excel at building relationships.", []),
        ("You excel at SQL reporting.", ["sql"]),
        ("Be the go-to person for the team.", []),
        ("Go-to person for Python questions.", ["python"]),
        ("Join us for the spring season.", []),
        ("Spring season hiring, Python required.", ["python"]),
        ("A node of the network.", []),
        ("Go above and beyond.", []),
        # The skill, said with context: capitalised mid-sentence, a cue word, or another skill nearby.
        ("Strong Excel skills", ["excel"]),
        ("Excel and SQL required.", ["excel", "sql"]),
        ("Experience with Java and Spring.", ["java", "spring boot"]),
        ("Go programming experience.", ["go"]),
        ("experience with go programming", ["go"]),
        ("Hands-on Node.js experience", ["node.js"]),
    ],
)
def test_ambiguous_skills_need_context(text, expected):
    assert find_skills(text) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("ML engineer", ["machine learning"]),
        ("Node developer", ["node.js"]),
        ("SAS and SPSS", ["sas", "spss"]),
        ("Scala, Agile, Jira", ["scala", "agile", "jira"]),
        ("Experience with Rails", ["ruby on rails"]),
        ("Ruby on Rails", ["ruby on rails"]),
    ],
)
def test_skills_added_after_the_qa_review(text, expected):
    assert find_skills(text) == expected


@pytest.mark.parametrize(
    "skill, expected",
    [("ML", "machine learning"), ("machine learning", "machine learning"), ("Node", "node.js"),
     ("node.js", "node.js"), ("NodeJS", "node.js"), ("Rails", "ruby on rails")],
)
def test_one_canonical_form_on_the_cv_and_the_posting_side(skill, expected):
    """A CV fact goes through canonicalize, a posting line through find_skills: both give the same name."""
    assert canonicalize(skill) == expected
    assert find_skills(f"Experience with {skill}.") == [expected]


@pytest.mark.parametrize("item", ["Excel (advanced)", "Excel", "- Go", "Node (basic)."])
def test_a_list_item_that_is_only_an_ambiguous_skill_counts(item):
    """A comma-separated skills list is split into items before reading levels (ai/fake_llm.py)."""
    assert len(find_skills(item)) == 1
