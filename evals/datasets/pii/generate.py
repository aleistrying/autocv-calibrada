"""Build the synthetic PII test set for `evals.pii_bench`: CV texts with planted personal data and exact spans.

    python -m evals.datasets.pii.generate            # writes evals/datasets/pii/cvs.jsonl (deterministic)

Everything here is invented: names are combined at random from common first and last names, phones use the
555-01xx fictional range (or the UK Ofcom drama ranges), emails and sites use example.* or made-up domains,
SIN-shaped numbers start with 0 (never assigned) and pass the Luhn check so a SIN detector can see them.
No real CV was used.

Each line of cvs.jsonl is one CV:
  id, layout, text,
  pii:  [{start, end, label, variant, text}]   what must be removed (the ground truth)
  keep: [{start, end, kind, text}]             what must survive (skills, cities, companies, titles, dates ...)

Gold PII spans hold the value only: "Phone: (416) 555-0138" marks "(416) 555-0138"; a link is marked without
"https://" and "www." (they identify no one). Labels: name, email, phone, url, handle, address, postal_code,
dob, id_number. Name variants say where the name sits (header, below a title, one word, a sign-off ...).
"""

from __future__ import annotations

import json
import random
from pathlib import Path

OUT = Path(__file__).with_name("cvs.jsonl")
SEED = 20261207
N_CVS = 50


class Doc:
    """A CV being written: plain text plus the spans of what it plants."""

    def __init__(self) -> None:
        self.text = ""
        self.pii: list[dict] = []
        self.keep: list[dict] = []

    def add(self, piece: str | tuple) -> None:
        """A piece is a plain string, ("pii", label, text, variant) or ("keep", kind, text). A name span also
        gets its form: hyphenated, accented or plain, whatever its position variant."""
        if isinstance(piece, str):
            self.text += piece
            return
        start = len(self.text)
        self.text += piece[2]
        if piece[0] == "pii":
            span = {"start": start, "end": len(self.text), "label": piece[1], "variant": piece[3],
                    "text": piece[2]}
            if piece[1] == "name":
                span["form"] = ("hyphenated" if "-" in piece[2] else "accented" if any(ord(c) > 127 for c in piece[2])
                                else "plain")
            self.pii.append(span)
        else:
            self.keep.append({"start": start, "end": len(self.text), "kind": piece[1], "text": piece[2]})

    def line(self, *pieces: str | tuple) -> None:
        for p in pieces:
            self.add(p)
        self.text += "\n"

    def row(self, left: list, right: list, width: int = 44) -> None:
        """A two-column line flattened by a PDF reader: left column padded with spaces, then the right one."""
        for p in left:
            self.add(p)
        self.text += " " * max(3, width - len(_plain(left)))
        for p in right:
            self.add(p)
        self.text += "\n"


def _plain(pieces: list) -> str:
    return "".join(p if isinstance(p, str) else p[2] for p in pieces)


def P(label: str, text: str, variant: str = "") -> tuple:
    return ("pii", label, text, variant)


def K(kind: str, text: str) -> tuple:
    return ("keep", kind, text)


def join(pieces: list, sep: str) -> list:
    out: list = []
    for i, p in enumerate(pieces):
        if i:
            out.append(sep)
        out.append(p)
    return out


# ---------------------------------------------------------------- pools (all fictional combinations)
PEOPLE = [  # (first, last, origin); several firsts double as a company or a city on purpose
    ("Jordan", "Blake", "en"), ("Grace", "Okafor", "en"), ("Sage", "Miller", "en"), ("Liam", "O'Neil", "en"),
    ("Victoria", "Hughes", "en"), ("Austin", "Reid", "en"), ("Regina", "Walsh", "en"), ("Morgan", "Hamilton", "en"),
    ("Marie-Claire", "Dubois-Tremblay", "fr"), ("Étienne", "Gagnon", "fr"), ("Amélie", "Côté", "fr"),
    ("Jean-Philippe", "Bélanger", "fr"), ("Noémie", "Lefèvre", "fr"), ("José", "Álvarez Núñez", "es"),
    ("María Fernanda", "Ríos", "es"), ("Sofía", "Castillo", "es"), ("Joaquín", "Peña", "es"),
    ("Lucía", "de la Cruz", "es"), ("Priya", "Nair", "in"), ("Arjun", "Mehta", "in"), ("Mei Lin", "Chen", "cn"),
    ("Hiroshi", "Tanaka", "jp"), ("Chinedu", "Okeke", "ng"), ("Amara", "Diallo", "sn"), ("Layla", "Haddad", "lb"),
    ("Omar", "Al-Sayed", "eg"), ("Lucas", "van der Berg", "nl"), ("Ingrid", "Solberg", "no"),
    ("Tomasz", "Wiśniewski", "pl"), ("Aisha", "Rahman", "bd"),
]
MONONYMS = ["Sundari", "Kaveh", "Anahí", "Yusra"]
THIRD_PARTY = [("Dr.", "Hannah", "Brooks"), ("Ms.", "Olivia", "Grant"), ("Mr.", "Daniel", "Ferreira"),
               ("Prof.", "Kenji", "Watanabe"), ("", "Fatima", "Zahra"), ("", "Paul", "Ménard")]

ROLES = [  # title, skills, credential, school
    ("Data Analyst", ["SQL", "Python", "Power BI", "Tableau", "Excel", "R"], "", "Example University (fictional)"),
    ("Full-Stack Developer", ["JavaScript", "Node.js", "Socket.io", "React", "Next.js", "Ruby on Rails", "Docker"],
     "", "Lambton College"),
    ("IT Support Specialist", ["IT support", "Active Directory", "Windows Server", "Jira", "ServiceNow", "Office 365"],
     "CompTIA A+", "Northbridge College (fictional)"),
    ("Registered Nurse", ["patient assessment", "IV therapy", "Epic charting", "BLS", "wound care"], "RN",
     "Université de Montréal"),
    ("Mechanical Engineer", ["SolidWorks", "AutoCAD", "GD&T", "MATLAB", "FEA"], "P.Eng.", "University of Waterloo"),
    ("Staff Accountant", ["QuickBooks", "Sage 50", "Excel", "Xero", "account reconciliation"], "CPA",
     "Example College (fictional)"),
    ("Data Scientist", ["Python", "PyTorch", "scikit-learn", "Julia", "Spark", "SQL"], "",
     "Universidad Nacional (fictional)"),
    ("Industrial Electrician", ["PLC programming", "Allen-Bradley", "motor controls", "blueprints"], "309A",
     "Mohawk College"),
    ("Backend Developer", ["Rust", "Go", "Kubernetes", "Flask", "Django", "Jenkins", "PostgreSQL"], "",
     "Example Institute of Technology (fictional)"),
    ("E-commerce Marketing Coordinator", ["Shopify", "HubSpot", "Google Analytics", "Amazon.com marketplace", "SEO"],
     "", "Humber College"),
    ("Elementary Teacher", ["lesson planning", "classroom management", "Google Classroom", "French immersion"], "OCT",
     "Example University (fictional)"),
    ("Social Worker", ["case management", "crisis intervention", "motivational interviewing"], "MSW, RSW",
     "Dalhousie University"),
]
COMPANIES = ["Jordan River Foundation (fictional)", "Grace Hospital (fictional)",
             "Sage Accounting Partners (fictional)",
             "Victoria Health Network (fictional)", "Austin Robotics (fictional)", "Morgan Freight Ltd (fictional)",
             "Example Cloud Inc. (fictional)", "Northwind Traders (fictional)", "Maple Leaf Logistics (fictional)",
             "Hamilton Steel Works (fictional)", "Côté & Fils Construction (fictional)", "Banco Ejemplo (fictional)"]
CITIES = ["Toronto, ON", "Ottawa, ON", "Montréal, QC", "Vancouver, BC", "Calgary, AB", "Halifax, NS", "Winnipeg, MB",
          "Sarnia, ON", "Victoria, BC", "Regina, SK", "Hamilton, ON", "London, ON", "Québec City, QC", "Saskatoon, SK"]
POSTAL = ["K1A 0B1", "M5V 2T6", "H2X 1Y4", "V6B 4Y8", "T2P 1J9", "B3H 4R2", "R3C 4T3", "N7T 7H5", "S4P 3Y2", "L8P 4R5"]
DATES = [("2019", "present"), ("Jan 2020", "Mar 2023"), ("2018", "2021"), ("May 2017", "Present"),
         ("Sept 2022", "Aug 2024"), ("2015", "2019")]


def _luhn_sin(rng: random.Random) -> str:
    """A 9-digit number starting with 0 (never assigned as a SIN) that passes the Luhn check."""
    while True:
        digits = "0" + "".join(rng.choice("0123456789") for _ in range(8))
        total = 0
        for i, ch in enumerate(digits):
            d = int(ch) * (2 if i % 2 else 1)
            total += d - 9 if d > 9 else d
        if total % 10 == 0:
            return f"{digits[:3]} {digits[3:6]} {digits[6:]}"


def _slug(s: str) -> str:
    table = str.maketrans("áéíóúàèâêîôûçñüëïśńŕ'", "aeiouaeaeioucnueisnr ")
    return "".join(ch for ch in s.lower().translate(table) if ch.isalnum())


def phone(rng: random.Random, i: int) -> tuple[str, str]:
    """(label prefix, number) in one of many formats."""
    area = rng.choice(["416", "613", "604", "514", "403", "902", "204", "519", "905", "647"])
    last = f"01{rng.randint(0, 99):02d}"
    options = [("", f"({area}) 555-{last}"), ("", f"{area}-555-{last}"), ("", f"{area}.555.{last}"),
               ("", f"+1 {area} 555 {last}"), ("Phone: ", f"{area} 555 {last}"), ("Tel. ", f"+1 ({area}) 555-{last}"),
               ("Mobile: ", "07700 900" + f"{rng.randint(100, 999)}"),
               ("", "+44 20 7946 0" + f"{rng.randint(100, 999)}"),
               ("", f"+34 612 345 {rng.randint(100, 999)}"), ("WhatsApp: ", f"+52 55 1234 {rng.randint(1000, 9999)}"),
               ("", f"+33 6 12 34 56 {rng.randint(10, 99)}"), ("Cell ", f"1-{area}-555-{last}")]
    return options[i % len(options)]


def email(first: str, last: str, i: int) -> str:
    f, ln = _slug(first), _slug(last)
    return [f"{f}.{ln}@example.com", f"{f[0]}{ln}{i:02d}@example.ca", f"{f}_{ln}@mail.example.org",
            f"contact@{f}{ln}.dev", f"{ln}.{f}@correo.example.es", f"{f}{i}@example.net"][i % 6]


def links(first: str, last: str, i: int) -> list[tuple[str, str]]:
    """[(shown prefix, gold link)]: the prefix is "https://" or "www." which identifies no one."""
    f, ln = _slug(first), _slug(last)
    options = [("", f"linkedin.com/in/{f}-{ln}"), ("https://www.", f"linkedin.com/in/{f}{ln}/"),
               ("", f"github.com/{f}{ln}-demo"), ("https://", f"github.com/{ln}{i}"), ("", f"{f}{ln}.dev"),
               ("www.", f"{f}{ln}.ca"), ("https://", f"{f}-{ln}.com/portfolio"), ("", f"{ln}-demo.github.io"),
               ("", f"behance.net/{f}{ln}"), ("https://", f"{f}.{ln}.me"), ("", f"portfolio.{f}{ln}.com"),
               ("", f"ca.linkedin.com/in/{ln}-{f}-{i}")]
    return [options[i % len(options)], options[(i * 5 + 3) % len(options)]]


def handle(first: str, last: str, i: int) -> tuple[str, str]:
    f, ln = _slug(first), _slug(last)
    return [("", f"@{f}_{ln}"), ("GitHub: ", f"{f}{ln}-dev"), ("Twitter: ", f"@{ln}{i}"),
            ("Instagram: ", f"{f}.{ln}.art"), ("Telegram: ", f"@{f}{i}")][i % 5]


def address(rng: random.Random, i: int) -> list:
    """Pieces of a street address line (no city), as a mix of street, unit and PO box spans."""
    n = rng.randint(12, 2400)
    options = [
        [P("address", f"{n} Maple Avenue", "street")],
        [P("address", f"{n} Rue Sainte-Catherine Ouest", "street_fr")],
        [P("address", f"Calle Falsa {n}", "street_es")],
        [P("address", f"Unit 5, {n} King St W", "unit_street")],
        [P("address", f"{n} Bay St.", "street"), ", ", P("address", "Suite 400", "unit")],
        [P("address", f"P.O. Box {n}", "po_box")],
        [P("address", f"Apt 4B, {n} Elm Street", "unit_street")],
        [P("address", f"{n} Lakeshore Blvd", "street")],
        [P("address", f"{n}-{rng.randint(10, 99)} Rideau Crescent", "street")],
        [P("address", f"{n} Chemin du Lac", "street_fr")],
    ]
    return options[i % len(options)]


def dob(rng: random.Random, i: int) -> tuple[str, str]:
    y, m, d = rng.randint(1975, 2003), rng.randint(1, 12), rng.randint(1, 28)
    months = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
              "November", "December"]
    mois = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
            "novembre", "décembre"]
    return [("DOB: ", f"{y}-{m:02d}-{d:02d}"), ("Date of birth: ", f"{d} {months[m - 1]} {y}"),
            ("Born: ", f"{months[m - 1]} {d}, {y}"), ("Age: ", f"{2026 - y}"),
            ("Fecha de nacimiento: ", f"{d:02d}/{m:02d}/{y}"), ("Né le ", f"{d} {mois[m - 1]} {y}")][i % 6]


def id_number(rng: random.Random, i: int) -> tuple[str, str]:
    return [("SIN: ", _luhn_sin(rng)), ("Passport No: ", f"AB{rng.randint(1000000, 9999999)}"),
            ("Driver's Licence: ",
             f"A{rng.randint(1000, 9999)}-{rng.randint(10000, 99999)}-{rng.randint(10000, 99999)}"),
            ("Social Insurance Number: ", _luhn_sin(rng).replace(" ", "")), ("NAS : ", _luhn_sin(rng)),
            ("SSN: ", f"{rng.randint(100, 899)}-{rng.randint(10, 99)}-{rng.randint(1000, 9999)}")][i % 6]


# ---------------------------------------------------------------- one CV
NAME_STYLES = ["header", "header_caps", "header_credential", "resume_title_then_name", "job_title_then_name",
               "label", "mononym", "honorific", "middle_initial", "header"]
LAYOUTS = ["one_column", "two_column", "bullet_heavy", "compact", "cover_letter"]


def build(i: int, rng: random.Random) -> dict:
    layout = LAYOUTS[i % len(LAYOUTS)]
    style = NAME_STYLES[i % len(NAME_STYLES)]
    first, last, origin = PEOPLE[i % len(PEOPLE)]
    if style == "mononym":
        first, last = MONONYMS[(i // len(NAME_STYLES)) % len(MONONYMS)], ""
    title, skills, cred, school = ROLES[i % len(ROLES)]
    if not cred and style == "header_credential":
        cred = "PMP"
    city = CITIES[(i * 3) % len(CITIES)]
    companies = [COMPANIES[(i * 7 + k) % len(COMPANIES)] for k in range(2)]
    d = Doc()

    full = f"{first} {last}".strip()
    shown = {"header_caps": full.upper(), "honorific": f"Dr. {full}", "middle_initial": f"{first} K. {last}"}.get(
        style, full)
    variant = {"header_caps": "all_caps", "honorific": "honorific", "middle_initial": "middle_initial",
               "mononym": "one_word", "resume_title_then_name": "below_doc_title",
               "job_title_then_name": "below_job_title", "label": "name_label",
               "header_credential": "with_credential"}.get(style, "header")
    name = P("name", shown, variant)

    # contact items, chosen so each category appears in a useful share of CVs
    contact: list = []
    if i % 10 != 7:
        contact.append(P("email", email(first, last or "cv", i), "name_inside" if i % 6 in (0, 1, 2, 3, 4) else ""))
    if i % 10 != 4:
        lab, num = phone(rng, i)
        contact.append([lab, P("phone", num, "labelled" if lab else ("intl" if num.startswith(("+3", "+4", "+5"))
                                                                        else "na"))])
    if i % 5 in (0, 1, 3):
        for prefix, link in links(first, last or "cv", i)[: 1 + (i % 2)]:
            contact.append([prefix, P("url", link, "scheme" if prefix else "bare")])
    if i % 4 == 2:
        lab, h = handle(first, last or "cv", i)
        contact.append([lab, P("handle", h, "labelled" if lab else "at")])
    addr: list = []
    if i % 2 == 0:
        addr = address(rng, i) + [", ", K("city", city)]
        if i % 4 == 0:
            addr += [" ", P("postal_code", POSTAL[i % len(POSTAL)])]
    personal: list = []
    if i % 5 == 1:
        lab, v = dob(rng, i)
        personal.append([lab, P("dob", v)])
    if i % 7 == 3:
        lab, v = id_number(rng, i)
        personal.append([lab, P("id_number", v)])

    def flat(items: list) -> list:
        out: list = []
        for it in items:
            out.extend(it if isinstance(it, list) else [it])
        return out

    sep = " · " if layout == "compact" else " | "

    # ---- header
    if style == "resume_title_then_name":
        d.line(["RESUME", "Curriculum Vitae", "CV"][i % 3])
        d.line(name)
        d.line(K("title", title), " | ", K("city", city))
    elif style == "job_title_then_name":
        d.line(K("title", title.upper()))
        d.line(name)
        d.line(K("city", city))
    elif style == "label":
        d.line("CURRICULUM VITAE")
        d.line("Name: ", name)
        d.line("City: ", K("city", city))
        d.line("Target role: ", K("title", title))
    elif layout == "two_column":
        d.row([name], ["SKILLS"])
        d.row([K("title", title)], [K("skill", skills[0]), ", ", K("skill", skills[1])])
        d.row([K("city", city)], [K("skill", skills[2])])
    else:
        head = [name] + ([", ", K("credential", cred)] if style == "header_credential" else [])
        d.line(*head)
        d.line(K("title", title), " | ", K("city", city))

    if layout == "two_column":
        for k, item in enumerate(contact + ([addr] if addr else []) + personal):
            right = [K("skill", skills[3 + k])] if 3 + k < len(skills) else ["LANGUAGES" if k == 3 else ""]
            d.row(flat([item]), right)
    elif layout == "compact":
        d.line(*flat(join(contact + personal, sep)))
        if addr:
            d.line(*addr)
    else:
        if contact:
            d.line(*flat(join(contact, sep)))
        if addr:
            d.line(*addr)
        if personal:
            d.line(*flat(join(personal, sep)))
    d.line()

    # ---- body
    if layout == "cover_letter":
        d.line("Dear Hiring Manager,")
        d.line()
        d.line("I am applying for the ", K("title", title), " role. For the last few years I worked at ",
               K("company", companies[0]), " in ", K("city", city), ", where I used ", K("skill", skills[0]),
               " and ", K("skill", skills[1]), " every day.")
        d.line()
        signoff = i % 4
        if signoff == 0:
            d.line("Sincerely,")
            d.line(P("name", full, "signoff"))
        elif signoff == 1:
            d.line("Kind regards,")
            d.line(P("name", first, "signoff_first"))
        elif signoff == 2:
            d.line("Thanks, ", P("name", first, "signoff_first"))
        else:
            d.line("Best,")
            d.line(P("name", f"{first[0]}. {last}" if last else first, "signoff_initial"))
        d.line()

    d.line("SUMMARY")
    if i % 3 == 0 and last:
        d.line(P("name", full, "body"), " is a ", K("title", title.lower()), " with ", str(3 + i % 8),
               " years of experience in ", K("city", city.split(",")[0]), ".")
    else:
        d.line(K("title", title), " with ", str(3 + i % 8), " years of experience using ", K("skill", skills[0]),
               " and ", K("skill", skills[-1]), ".")
    d.line()

    d.line("EXPERIENCE")
    for k, comp in enumerate(companies):
        start, end = DATES[(i + k) % len(DATES)]
        bullet = "- " if layout != "bullet_heavy" else "• "
        d.line(K("title", title if k == 0 else "Junior " + title), ", ", K("company", comp), ", ",
               K("city", CITIES[(i + k * 5) % len(CITIES)].split(",")[0]), " - ", K("date", start), " to ",
               K("date", end))
        d.line(bullet, "Used ", K("skill", skills[(k + 1) % len(skills)]), " and ",
               K("skill", skills[(k + 2) % len(skills)]),
               " for ", str(10 + i), " projects.")
        if layout == "bullet_heavy":
            d.line(bullet, "Trained ", str(2 + k), " new staff on ", K("skill", skills[(k + 3) % len(skills)]), ".")
            d.line(bullet, "Reported to the ", K("city", CITIES[(i + 2) % len(CITIES)].split(",")[0]), " office.")
    if i % 6 == 5 and last:
        d.line("- Recognised as \"", P("name", f"{last}, {first}", "body_reversed"), "\" on the team award list.")
    d.line()

    d.line("EDUCATION")
    d.line(K("school", school), ", ", K("date", str(2010 + i % 12)))
    if cred:
        d.line("Credential: ", K("credential", cred))
    d.line()

    if layout != "two_column":
        d.line("SKILLS")
        d.line(*join([K("skill", s) for s in skills], ", "))
        d.line()

    if i % 4 == 1:
        hon, rf, rl = THIRD_PARTY[i % len(THIRD_PARTY)]
        d.line("REFERENCES")
        lab, num = phone(rng, i + 1)
        d.line((hon + " " if hon else ""), P("name", f"{rf} {rl}", "third_party"), ", Manager, ",
               K("company", companies[1]), " - ", P("phone", num, "third_party"))
    elif i % 4 == 3:
        d.line("References available on request.")

    return {"id": f"pii-{i + 1:03d}", "layout": layout, "text": d.text, "pii": d.pii, "keep": d.keep}


def generate(n: int = N_CVS, seed: int = SEED) -> list[dict]:
    rng = random.Random(seed)
    return [build(i, rng) for i in range(n)]


def main() -> None:
    rows = generate()
    with OUT.open("w", encoding="utf-8") as fh:
        for row in rows:
            for span in row["pii"] + row["keep"]:  # every span must point at its own text
                assert row["text"][span["start"]:span["end"]] == span["text"]
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    labels: dict[str, int] = {}
    for row in rows:
        for span in row["pii"]:
            labels[span["label"]] = labels.get(span["label"], 0) + 1
    print(f"wrote {len(rows)} CVs to {OUT}: " + ", ".join(f"{k} {v}" for k, v in sorted(labels.items())))


if __name__ == "__main__":
    main()
