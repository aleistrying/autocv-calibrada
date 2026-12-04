"""Generate synthetic profiles for human matching evaluation."""

import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LABELS_DIR = ROOT / "data" / "labels"
CV_DIR = LABELS_DIR / "cvs"

PROFESSIONS = [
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
]

PROFILES_PER_PROFESSION = 5

PROFILE_SPECS = [
    {
        "key": "data_01",
        "profession": "data",
        "profile_type": "experienced",
        "title": "Senior Data Analyst",
        "target_titles": ["Data Analyst", "BI Analyst"],
        "years": 5,
        "skills": {
            "sql": 3,
            "python": 3,
            "power bi": 3,
            "excel": 3,
            "data visualization": 3,
            "statistics": 2
        },
        "education": "bachelor",
        "locations": ["Ottawa, ON"],
        "work_modes": ["hybrid", "remote"],
        "languages": {"english": 3},
        "licences": [],
        "domains": ["healthcare", "public sector"],
        "hard_constraints": ["location"]
    },
    {
        "key": "data_02",
        "profession": "data",
        "profile_type": "junior",
        "title": "Junior Data Analyst",
        "target_titles": ["Data Analyst"],
        "years": 1,
        "skills": {
            "sql": 2,
            "excel": 2,
            "tableau": 1,
            "python": 1
        },
        "education": "diploma",
        "locations": ["Toronto, ON"],
        "work_modes": ["onsite", "hybrid", "remote"],
        "languages": {"english": 3},
        "licences": [],
        "domains": ["retail"],
        "hard_constraints": ["location"]
    },
    {
        "key": "data_03",
        "profession": "data",
        "profile_type": "specialist",
        "title": "Data Scientist",
        "target_titles": ["Data Scientist"],
        "years": 3,
        "skills": {
            "python": 3,
            "sql": 2,
            "machine learning": 3,
            "scikit-learn": 3,
            "statistics": 3,
            "r": 2
        },
        "education": "master",
        "locations": ["Montreal, QC"],
        "work_modes": ["hybrid", "remote"],
        "languages": {"english": 3, "french": 3},
        "licences": [],
        "domains": ["finance"],
        "hard_constraints": ["location"]
    },
    {
        "key": "data_04",
        "profession": "data",
        "profile_type": "near_match",
        "title": "Business Intelligence Analyst",
        "target_titles": ["BI Analyst", "Data Analyst"],
        "years": 2,
        "skills": {
            "power bi": 3,
            "excel": 3,
            "etl": 2,
            "data visualization": 2
        },
        "education": "bachelor",
        "locations": ["Ottawa, ON"],
        "work_modes": ["remote"],
        "languages": {"english": 3, "french": 1},
        "licences": [],
        "domains": ["retail"],
        "hard_constraints": ["location", "work_mode"]
    },
    {
        "key": "data_05",
        "profession": "data",
        "profile_type": "career_changer",
        "title": "Financial Analyst",
        "target_titles": ["Data Analyst", "BI Analyst"],
        "years": 4,
        "skills": {
            "excel": 3,
            "sql": 2,
            "financial modeling": 3,
            "power bi": 1,
            "python": 1
        },
        "education": "bachelor",
        "locations": ["Toronto, ON"],
        "work_modes": ["hybrid", "remote"],
        "languages": {"english": 3},
        "licences": [],
        "domains": ["finance", "accounting"],
        "hard_constraints": ["location"]
    }
]

def create_profile(
    key,
    profession,
    profile_type,
    title,
    target_titles,
    years,
    skills,
    education,
    locations,
    work_modes,
    languages,
    licences,
    domains,
    hard_constraints
):
    """Create a synthetic candidate specification."""

    return {
        "key": key,
        "profession": profession,
        "profile_type": profile_type,
        "title": title,
        "target_titles": target_titles,
        "years": years,
        "skills": skills,
        "education": education,
        "locations": locations,
        "work_modes": work_modes,
        "languages": languages,
        "licences": licences,
        "domains": domains,
        "hard_constraints": hard_constraints
    }

SOFTWARE_PROFILES = [
    create_profile(
        key="software_01",
        profession="software",
        profile_type="experienced",
        title="Python Developer",
        target_titles=["Software Developer", "Backend Developer"],
        years=5,
        skills={
            "python": 3,
            "django": 3,
            "rest apis": 3,
            "git": 3,
            "docker": 2,
            "sql": 2
        },
        education="bachelor",
        locations=["Ottawa, ON"],
        work_modes=["hybrid", "remote"],
        languages={"english": 3},
        licences=[],
        domains=["software"],
        hard_constraints=["location"]
    ),
    create_profile(
        key="software_02",
        profession="software",
        profile_type="junior",
        title="Junior Software Developer",
        target_titles=["Junior Software Developer"],
        years=1,
        skills={
            "python": 2,
            "git": 2,
            "django": 1,
            "html": 2,
            "css": 2
        },
        education="diploma",
        locations=["Ottawa, ON"],
        work_modes=["hybrid", "remote"],
        languages={"english": 3},
        licences=[],
        domains=["software"],
        hard_constraints=["location"]
    ),
    create_profile(
        key="software_03",
        profession="software",
        profile_type="specialist",
        title="DevOps Engineer",
        target_titles=["DevOps Engineer", "Cloud Engineer"],
        years=6,
        skills={
            "aws": 3,
            "kubernetes": 3,
            "docker": 3,
            "ci/cd": 3,
            "linux": 3,
            "python": 2
        },
        education="bachelor",
        locations=["Vancouver, BC"],
        work_modes=["hybrid", "remote"],
        languages={"english": 3},
        licences=[],
        domains=["software", "cloud computing"],
        hard_constraints=["location"]
    ),
    create_profile(
        key="software_04",
        profession="software",
        profile_type="near_match",
        title="Frontend Developer",
        target_titles=["Frontend Developer", "Full-Stack Developer"],
        years=3,
        skills={
            "react": 3,
            "javascript": 3,
            "typescript": 2,
            "html": 3,
            "css": 3,
            "node.js": 1
        },
        education="diploma",
        locations=["Toronto, ON"],
        work_modes=["remote"],
        languages={"english": 3},
        licences=[],
        domains=["software", "education"],
        hard_constraints=["location", "work_mode"]
    ),
    create_profile(
        key="software_05",
        profession="software",
        profile_type="career_changer",
        title="Data Engineer",
        target_titles=["Backend Developer", "Software Developer"],
        years=4,
        skills={
            "python": 3,
            "sql": 3,
            "etl": 3,
            "aws": 2,
            "docker": 2,
            "git": 2,
            "rest apis": 1
        },
        education="bachelor",
        locations=["Toronto, ON", "Ottawa, ON"],
        work_modes=["hybrid", "remote"],
        languages={"english": 3},
        licences=[],
        domains=["data", "finance"],
        hard_constraints=["location"]
    )
]

CYBERSECURITY_PROFILES = [
    create_profile(
        "cybersecurity_01", "cybersecurity", "experienced",
        "SOC Analyst",
        ["SOC Analyst", "Cybersecurity Analyst"],
        5,
        {
            "siem": 3, "splunk": 3,
            "incident response": 3, "network security": 3,
            "python": 2
        },
        "bachelor",
        ["Ottawa, ON"],
        ["onsite", "hybrid"],
        {"english": 3},
        ["Security+"],
        ["cybersecurity"],
        ["location"]
    ),
    create_profile(
        "cybersecurity_02", "cybersecurity", "junior",
        "Junior Security Analyst",
        ["SOC Analyst", "Security Analyst"],
        1,
        {
            "siem": 1, "splunk": 1,
            "network security": 2, "linux": 2
        },
        "diploma",
        ["Ottawa, ON"],
        ["onsite", "hybrid", "remote"],
        {"english": 3},
        [],
        ["information technology"],
        ["location"]
    ),
    create_profile(
        "cybersecurity_03", "cybersecurity", "specialist",
        "IAM Specialist",
        ["Identity and Access Management Specialist"],
        5,
        {
            "iam": 3, "active directory": 3,
            "aws": 2, "python": 2, "risk assessment": 2
        },
        "bachelor",
        ["Toronto, ON"],
        ["hybrid", "remote"],
        {"english": 3},
        [],
        ["cybersecurity", "finance"],
        ["location"]
    ),
    create_profile(
        "cybersecurity_04", "cybersecurity", "near_match",
        "Network Administrator",
        ["Cybersecurity Analyst", "Security Engineer"],
        4,
        {
            "network security": 3, "linux": 3,
            "aws": 2, "vulnerability management": 1
        },
        "diploma",
        ["Calgary, AB"],
        ["onsite", "hybrid"],
        {"english": 3},
        [],
        ["information technology"],
        ["location"]
    ),
    create_profile(
        "cybersecurity_05", "cybersecurity", "career_changer",
        "Insurance Risk Analyst",
        ["Cybersecurity Analyst", "Cyber Risk Analyst"],
        4,
        {
            "risk assessment": 3, "excel": 3,
            "network security": 2,
            "incident response": 1,
            "vulnerability management": 2
        },
        "bachelor",
        ["Ottawa, ON", "Toronto, ON"],
        ["hybrid", "remote"],
        {"english": 3},
        [],
        ["insurance", "finance"],
        ["location"]
    )
]

MECHANICAL_PROFILES = [
    create_profile(
        "mechanical_01", "mechanical", "experienced",
        "Mechanical Engineer",
        ["Mechanical Engineer", "Mechanical Design Engineer"],
        6,
        {
            "solidworks": 3, "gd&t": 3,
            "autocad": 3, "fea": 3, "matlab": 2
        },
        "bachelor",
        ["Toronto, ON", "Mississauga, ON"],
        ["onsite", "hybrid"],
        {"english": 3},
        ["P.Eng."],
        ["manufacturing"],
        ["location"]
    ),
    create_profile(
        "mechanical_02", "mechanical", "junior",
        "Junior Mechanical Engineer",
        ["Mechanical Engineer", "Mechanical Designer"],
        1,
        {
            "solidworks": 2, "autocad": 2,
            "gd&t": 1, "matlab": 2
        },
        "bachelor",
        ["Toronto, ON"],
        ["onsite", "hybrid"],
        {"english": 3},
        ["EIT"],
        ["manufacturing"],
        ["location"]
    ),
    create_profile(
        "mechanical_03", "mechanical", "specialist",
        "HVAC Mechanical Engineer",
        ["HVAC Mechanical Engineer", "Mechanical Engineer"],
        7,
        {
            "hvac design": 3, "autocad": 3,
            "revit": 3, "bim": 2
        },
        "master",
        ["Ottawa, ON"],
        ["onsite", "hybrid"],
        {"english": 3, "french": 2},
        ["P.Eng."],
        ["building systems"],
        ["location"]
    ),
    create_profile(
        "mechanical_04", "mechanical", "near_match",
        "Mechanical Design Technician",
        ["Mechanical Design Engineer", "CAD Technician"],
        3,
        {
            "solidworks": 3, "autocad": 3,
            "gd&t": 2, "blueprint reading": 3
        },
        "diploma",
        ["Toronto, ON", "Mississauga, ON"],
        ["onsite", "hybrid"],
        {"english": 3},
        [],
        ["manufacturing"],
        ["location"]
    ),
    create_profile(
        "mechanical_05", "mechanical", "career_changer",
        "Industrial Engineer",
        ["Manufacturing Engineer", "Mechanical Engineer"],
        4,
        {
            "lean manufacturing": 3, "six sigma": 3,
            "autocad": 2, "excel": 3,
            "process improvement": 3
        },
        "bachelor",
        ["Windsor, ON", "Toronto, ON"],
        ["onsite", "hybrid"],
        {"english": 3},
        [],
        ["manufacturing", "automotive"],
        ["location"]
    )
]

ARCHITECTURE_PROFILES = [
    create_profile(
        "architecture_01", "architecture", "experienced",
        "Architectural Designer",
        ["Architectural Designer", "BIM Coordinator"],
        6,
        {
            "revit": 3, "autocad": 3,
            "sketchup": 3, "bim": 3,
            "navisworks": 2
        },
        "master",
        ["Toronto, ON"],
        ["onsite", "hybrid"],
        {"english": 3},
        [],
        ["construction", "building systems"],
        ["location"]
    ),
    create_profile(
        "architecture_02", "architecture", "junior",
        "Junior CAD Technician",
        ["CAD Technician", "CAD Drafter"],
        1,
        {
            "autocad": 2, "civil 3d": 1,
            "revit": 1, "blueprint reading": 2
        },
        "diploma",
        ["Toronto, ON"],
        ["onsite", "hybrid"],
        {"english": 3},
        [],
        ["construction"],
        ["location"]
    ),
    create_profile(
        "architecture_03", "architecture", "specialist",
        "BIM Coordinator",
        ["BIM Coordinator", "BIM Specialist"],
        5,
        {
            "revit": 3, "navisworks": 3,
            "bim": 3, "autocad": 2
        },
        "bachelor",
        ["Toronto, ON", "Mississauga, ON"],
        ["hybrid", "onsite"],
        {"english": 3},
        [],
        ["construction", "building systems"],
        ["location"]
    ),
    create_profile(
        "architecture_04", "architecture", "near_match",
        "Architecture Graduate",
        ["Intern Architect", "Architectural Designer"],
        1,
        {
            "revit": 2, "sketchup": 3,
            "autocad": 2, "bim": 1
        },
        "master",
        ["Toronto, ON"],
        ["hybrid", "onsite"],
        {"english": 3},
        [],
        ["construction"],
        ["location"]
    ),
    create_profile(
        "architecture_05", "architecture", "career_changer",
        "Mechanical Designer",
        ["CAD Technician", "BIM Coordinator"],
        5,
        {
            "autocad": 3, "solidworks": 3,
            "gd&t": 2, "revit": 2,
            "civil 3d": 1
        },
        "bachelor",
        ["Toronto, ON"],
        ["onsite", "hybrid"],
        {"english": 3},
        [],
        ["manufacturing", "building systems"],
        ["location"]
    )
]

INSURANCE_PROFILES = [
    create_profile(
        "insurance_01", "insurance", "experienced",
        "Property Claims Adjuster",
        ["Claims Adjuster", "Claims Specialist"],
        6,
        {
            "claims handling": 3, "customer service": 3,
            "risk assessment": 3, "negotiation": 3,
            "excel": 2
        },
        "diploma",
        ["Toronto, ON"],
        ["hybrid", "onsite"],
        {"english": 3},
        ["Ontario general insurance adjuster licence"],
        ["insurance"],
        ["location"]
    ),
    create_profile(
        "insurance_02", "insurance", "junior",
        "Insurance Assistant",
        ["Claims Adjuster", "Insurance Assistant"],
        1,
        {
            "customer service": 3, "claims handling": 1,
            "excel": 2, "risk assessment": 1
        },
        "diploma",
        ["Toronto, ON"],
        ["hybrid", "onsite"],
        {"english": 3},
        [],
        ["insurance"],
        ["location"]
    ),
    create_profile(
        "insurance_03", "insurance", "specialist",
        "Commercial Underwriter",
        ["Commercial Lines Underwriter"],
        5,
        {
            "underwriting": 3, "risk assessment": 3,
            "excel": 3, "financial modeling": 2,
            "customer service": 2
        },
        "bachelor",
        ["Toronto, ON"],
        ["hybrid", "remote"],
        {"english": 3},
        [],
        ["insurance", "finance"],
        ["location"]
    ),
    create_profile(
        "insurance_04", "insurance", "near_match",
        "Customer Service Representative",
        ["Life Insurance Advisor", "Insurance Advisor"],
        3,
        {
            "customer service": 3, "sales": 3,
            "negotiation": 2, "financial modeling": 1
        },
        "diploma",
        ["Ottawa, ON"],
        ["onsite", "hybrid"],
        {"english": 3, "french": 2},
        [],
        ["insurance", "customer service"],
        ["location"]
    ),
    create_profile(
        "insurance_05", "insurance", "career_changer",
        "Business Intelligence Analyst",
        ["Insurance Data Analyst", "Risk Analyst"],
        4,
        {
            "sql": 3, "excel": 3,
            "python": 2, "power bi": 3,
            "statistics": 2
        },
        "bachelor",
        ["Ottawa, ON"],
        ["remote", "hybrid"],
        {"english": 3},
        [],
        ["retail", "finance"],
        ["location"]
    )
]

LEGAL_PROFILES = [
    create_profile(
        "legal_01", "legal", "experienced",
        "Law Clerk",
        ["Law Clerk", "Litigation Law Clerk"],
        6,
        {
            "litigation support": 3, "legal drafting": 3,
            "legal research": 3, "e-discovery": 2
        },
        "diploma",
        ["Toronto, ON"],
        ["onsite", "hybrid"],
        {"english": 3},
        [],
        ["legal"],
        ["location"]
    ),
    create_profile(
        "legal_02", "legal", "junior",
        "Legal Assistant",
        ["Law Clerk", "Legal Assistant"],
        1,
        {
            "legal drafting": 2, "legal research": 1,
            "customer service": 2, "excel": 2
        },
        "diploma",
        ["Ottawa, ON", "Toronto, ON"],
        ["onsite", "hybrid"],
        {"english": 3},
        [],
        ["legal"],
        ["location"]
    ),
    create_profile(
        "legal_03", "legal", "specialist",
        "Paralegal",
        ["Paralegal"],
        5,
        {
            "legal research": 3, "legal drafting": 3,
            "litigation support": 3, "customer service": 2
        },
        "diploma",
        ["Ottawa, ON"],
        ["onsite", "hybrid"],
        {"english": 3, "french": 3},
        ["LSO paralegal licence"],
        ["legal"],
        ["location"]
    ),
    create_profile(
        "legal_04", "legal", "near_match",
        "Legal Consultant",
        ["Corporate Lawyer", "Legal Consultant"],
        5,
        {
            "legal drafting": 3, "legal research": 3,
            "negotiation": 3, "contract management": 2
        },
        "master",
        ["Toronto, ON"],
        ["hybrid", "onsite"],
        {"english": 3},
        [],
        ["legal", "finance"],
        ["location"]
    ),
    create_profile(
        "legal_05", "legal", "career_changer",
        "Data Analyst",
        ["e-Discovery Analyst", "Legal Data Analyst"],
        3,
        {
            "sql": 3, "excel": 3,
            "python": 2, "e-discovery": 1,
            "data visualization": 2
        },
        "bachelor",
        ["Ottawa, ON"],
        ["hybrid", "remote"],
        {"english": 3},
        [],
        ["data", "public sector"],
        ["location"]
    )
]

NURSING_PROFILES = [
    create_profile(
        "nursing_01", "nursing", "experienced",
        "Registered Nurse",
        ["Registered Nurse"],
        7,
        {
            "patient assessment": 3,
            "medication administration": 3,
            "care planning": 3,
            "electronic health records": 3
        },
        "bachelor",
        ["Ottawa, ON"],
        ["onsite"],
        {"english": 3},
        ["CNO registration (RN)"],
        ["healthcare"],
        ["location"]
    ),
    create_profile(
        "nursing_02", "nursing", "junior",
        "Registered Practical Nurse",
        ["Registered Practical Nurse"],
        1,
        {
            "medication administration": 2,
            "care planning": 2,
            "patient assessment": 2,
            "electronic health records": 1
        },
        "diploma",
        ["Kingston, ON"],
        ["onsite"],
        {"english": 3},
        ["CNO registration (RPN)"],
        ["healthcare"],
        ["location"]
    ),
    create_profile(
        "nursing_03", "nursing", "specialist",
        "Clinical Informatics Nurse",
        ["Clinical Informatics Nurse"],
        6,
        {
            "electronic health records": 3,
            "patient assessment": 3,
            "data visualization": 3,
            "sql": 2, "excel": 3
        },
        "master",
        ["Ottawa, ON"],
        ["hybrid", "onsite"],
        {"english": 3, "french": 2},
        ["CNO registration (RN)"],
        ["healthcare", "data"],
        ["location"]
    ),
    create_profile(
        "nursing_04", "nursing", "near_match",
        "Internationally Educated Nurse",
        ["Registered Nurse"],
        5,
        {
            "patient assessment": 3,
            "medication administration": 3,
            "care planning": 3,
            "electronic health records": 2
        },
        "bachelor",
        ["Ottawa, ON"],
        ["onsite"],
        {"english": 3},
        [],
        ["healthcare"],
        ["location"]
    ),
    create_profile(
        "nursing_05", "nursing", "career_changer",
        "Healthcare Data Analyst",
        ["Clinical Informatics Nurse", "Health Informatics Analyst"],
        4,
        {
            "electronic health records": 3,
            "data visualization": 3,
            "sql": 3, "python": 2,
            "power bi": 3
        },
        "bachelor",
        ["Ottawa, ON"],
        ["hybrid", "remote"],
        {"english": 3},
        [],
        ["healthcare", "data"],
        ["location"]
    )
]

ACCOUNTING_PROFILES = [
    create_profile(
        "accounting_01", "accounting", "experienced",
        "Staff Accountant",
        ["Staff Accountant", "Accountant"],
        5,
        {
            "account reconciliation": 3,
            "quickbooks": 3, "excel": 3,
            "payroll": 2, "financial reporting": 3
        },
        "bachelor",
        ["Ottawa, ON"],
        ["hybrid", "onsite"],
        {"english": 3},
        [],
        ["accounting"],
        ["location"]
    ),
    create_profile(
        "accounting_02", "accounting", "junior",
        "Accounting Assistant",
        ["Staff Accountant", "Accounting Assistant"],
        1,
        {
            "account reconciliation": 2,
            "quickbooks": 1, "excel": 2,
            "bookkeeping": 2
        },
        "diploma",
        ["Ottawa, ON"],
        ["hybrid", "onsite"],
        {"english": 3},
        [],
        ["accounting"],
        ["location"]
    ),
    create_profile(
        "accounting_03", "accounting", "specialist",
        "Senior Accountant",
        ["Senior Accountant", "Financial Controller"],
        8,
        {
            "financial reporting": 3, "ifrs": 3,
            "account reconciliation": 3,
            "financial modeling": 3, "excel": 3
        },
        "master",
        ["Toronto, ON"],
        ["hybrid", "onsite"],
        {"english": 3},
        ["CPA"],
        ["accounting", "finance"],
        ["location"]
    ),
    create_profile(
        "accounting_04", "accounting", "near_match",
        "Financial Accountant",
        ["Senior Accountant", "Financial Analyst"],
        5,
        {
            "financial reporting": 3, "ifrs": 2,
            "account reconciliation": 3,
            "financial modeling": 2, "excel": 3
        },
        "bachelor",
        ["Toronto, ON", "Ottawa, ON"],
        ["hybrid", "remote"],
        {"english": 3},
        [],
        ["accounting", "finance"],
        ["location"]
    ),
    create_profile(
        "accounting_05", "accounting", "career_changer",
        "Human Resources Coordinator",
        ["Payroll Specialist", "Payroll Analyst"],
        4,
        {
            "payroll": 3, "excel": 3,
            "account reconciliation": 2,
            "customer service": 3,
            "data analysis": 2
        },
        "bachelor",
        ["Mississauga, ON", "Toronto, ON"],
        ["onsite", "hybrid"],
        {"english": 3},
        [],
        ["human resources", "payroll"],
        ["location"]
    )
]

TRADES_PROFILES = [
    create_profile(
        "trades_01", "trades", "experienced",
        "Industrial Electrician",
        ["Industrial Electrician"],
        7,
        {
            "electrical troubleshooting": 3,
            "plc programming": 3,
            "blueprint reading": 3,
            "preventive maintenance": 3
        },
        "diploma",
        ["Hamilton, ON"],
        ["onsite"],
        {"english": 3},
        ["309A certificate of qualification"],
        ["manufacturing"],
        ["location"]
    ),
    create_profile(
        "trades_02", "trades", "junior",
        "Electrical Apprentice",
        ["Industrial Electrician", "Electrical Technician"],
        1,
        {
            "electrical troubleshooting": 2,
            "plc programming": 1,
            "blueprint reading": 2,
            "preventive maintenance": 1
        },
        "diploma",
        ["Hamilton, ON"],
        ["onsite"],
        {"english": 3},
        [],
        ["manufacturing"],
        ["location"]
    ),
    create_profile(
        "trades_03", "trades", "specialist",
        "HVAC Service Technician",
        ["HVAC Service Technician"],
        6,
        {
            "preventive maintenance": 3,
            "blueprint reading": 3,
            "hvac design": 3,
            "electrical troubleshooting": 2
        },
        "diploma",
        ["Toronto, ON"],
        ["onsite"],
        {"english": 3},
        ["313A certificate", "G2 gas licence"],
        ["building systems"],
        ["location"]
    ),
    create_profile(
        "trades_04", "trades", "near_match",
        "Maintenance Technician",
        ["HVAC Service Technician", "Maintenance Technician"],
        4,
        {
            "preventive maintenance": 3,
            "blueprint reading": 3,
            "electrical troubleshooting": 3,
            "hvac design": 1
        },
        "diploma",
        ["Toronto, ON"],
        ["onsite"],
        {"english": 3},
        ["G2 gas licence"],
        ["manufacturing", "building systems"],
        ["location"]
    ),
    create_profile(
        "trades_05", "trades", "career_changer",
        "Mechanical Design Technician",
        ["CNC Machinist", "CNC Programmer"],
        4,
        {
            "solidworks": 3, "gd&t": 3,
            "blueprint reading": 3,
            "cam": 2, "cnc programming": 1
        },
        "diploma",
        ["Toronto, ON"],
        ["onsite"],
        {"english": 3},
        [],
        ["manufacturing"],
        ["location"]
    )
]

PROFILE_SPECS.extend(TRADES_PROFILES)

PROFILE_SPECS.extend(ACCOUNTING_PROFILES)

PROFILE_SPECS.extend(NURSING_PROFILES)

PROFILE_SPECS.extend(LEGAL_PROFILES)

PROFILE_SPECS.extend(INSURANCE_PROFILES)

PROFILE_SPECS.extend(ARCHITECTURE_PROFILES)

PROFILE_SPECS.extend(MECHANICAL_PROFILES)

PROFILE_SPECS.extend(CYBERSECURITY_PROFILES)

PROFILE_SPECS.extend(SOFTWARE_PROFILES)

def build_user(profile):
    """Convert a profile specification into a user record."""

    return {
        "key": profile["key"],
        "email": f'{profile["key"]}@example.com',
        "display_name": profile["key"],
        "preferences": {
            "target_titles": profile["target_titles"],
            "locations": profile["locations"],
            "work_modes": profile["work_modes"],
            "min_salary_cad": None,
            "education_level": profile["education"],
            "hard_constraints": profile["hard_constraints"],
            "feed_cap": 10,
            "posted_within_days": 30
        }
    }

def build_fact(
    user_key,
    kind,
    value,
    evidence_quote,
    level=None,
    years=None
):
    """Create a single synthetic profile fact."""

    return {
        "user": user_key,
        "kind": kind,
        "value": value,
        "level": level,
        "years": years,
        "evidence_quote": evidence_quote,
        "source": "cv",
        "confirmed": True,
        "valid_until": None
    }

def build_facts(profile):
    """Generate confirmed facts for a synthetic profile."""

    facts = []
    user_key = profile["key"]

    level_names = {
        1: "Basic",
        2: "Intermediate",
        3: "Advanced"
    }

    # Skills
    for skill, level in profile["skills"].items():

        quote = f"{level_names[level]} proficiency in {skill}."

        fact = build_fact(
            user_key=user_key,
            kind="skill",
            value=skill,
            evidence_quote=quote,
            level=level
        )

        facts.append(fact)

    # Education
    facts.append(
        build_fact(
            user_key=user_key,
            kind="education",
            value=profile["education"],
            evidence_quote=(
                f'Completed education at {profile["education"]} level.'
            )
        )
    )

    # Professional experience
    facts.append(
        build_fact(
            user_key=user_key,
            kind="experience",
            value=profile["title"],
            evidence_quote=(
                f'{profile["years"]} years of experience '
                f'as a {profile["title"]}.'
            ),
            years=profile["years"]
        )
    )

    # Languages
    for language, level in profile["languages"].items():

        facts.append(
            build_fact(
                user_key=user_key,
                kind="language",
                value=language,
                evidence_quote=(
                    f"{level_names[level]} proficiency in {language}."
                ),
                level=level
            )
        )

    # Professional licences
    for licence in profile["licences"]:

        facts.append(
            build_fact(
                user_key=user_key,
                kind="licence",
                value=licence,
                evidence_quote=f"Holds {licence}."
            )
        )

    # Industry domains
    for domain in profile["domains"]:

        facts.append(
            build_fact(
                user_key=user_key,
                kind="domain",
                value=domain,
                evidence_quote=f"Professional experience in {domain}."
            )
        )

    return facts
def build_cv(profile, facts):
    """Create a synthetic CV using confirmed profile facts."""

    sections = {
        "experience": "PROFESSIONAL EXPERIENCE",
        "education": "EDUCATION",
        "skill": "TECHNICAL SKILLS",
        "language": "LANGUAGES",
        "licence": "PROFESSIONAL LICENCES",
        "domain": "INDUSTRY EXPERIENCE"
    }

    lines = [
        profile["key"],
        profile["title"],
        "Synthetic CV for evaluation purposes only."
    ]

    for kind, section in sections.items():

        section_facts = [
            fact for fact in facts
            if fact["kind"] == kind
        ]

        if section_facts:
            lines.append("")
            lines.append(section)

            for fact in section_facts:
                lines.append(fact["evidence_quote"])

    return "\n".join(lines)

def write_jsonl(file_path, records):
    """Write records to a JSON Lines file."""

    with open(file_path, "w", encoding="utf-8") as file:

        for record in records:
            file.write(
                json.dumps(record, ensure_ascii=False) + "\n"
            )

print("Total profiles:", len(PROFILE_SPECS))

profession_counts = Counter(
    profile["profession"]
    for profile in PROFILE_SPECS
)

profile_type_counts = Counter(
    profile["profile_type"]
    for profile in PROFILE_SPECS
)

profile_keys = [
    profile["key"]
    for profile in PROFILE_SPECS
]

# Validate total number of profiles
assert len(PROFILE_SPECS) == 50, \
    "Expected 50 profiles"

# Validate unique profile keys
assert len(profile_keys) == len(set(profile_keys)), \
    "Duplicate profile keys found"

# Validate profession names
assert set(profession_counts) == set(PROFESSIONS), \
    "Missing or unexpected professions"

# Validate profiles per profession
for profession, count in profession_counts.items():
    assert count == PROFILES_PER_PROFESSION, \
        f"Incorrect profile count for {profession}"

# Validate profile types
expected_types = {
    "experienced", "junior", "specialist",
    "near_match", "career_changer"
}

assert set(profile_type_counts) == expected_types, \
    "Missing or unexpected profile types"

for profession in PROFESSIONS:
    types = {
        profile["profile_type"]
        for profile in PROFILE_SPECS
        if profile["profession"] == profession
    }

    assert types == expected_types, \
        f"Incorrect profile types for {profession}"

# Validate skill and language levels
for profile in PROFILE_SPECS:
    for skill, level in profile["skills"].items():
        assert level in [1, 2, 3], \
            f"Invalid skill level: {skill}"

    for language, level in profile["languages"].items():
        assert level in [1, 2, 3], \
            f"Invalid language level: {language}"

print("\nProfiles by profession:")

for profession, count in profession_counts.items():
    print(profession, count)

print("\nProfiles by type:")

for profile_type, count in profile_type_counts.items():
    print(profile_type, count)

print("\nValidation passed.")

def main():
    """Generate synthetic users, facts and CVs."""

    CV_DIR.mkdir(parents=True, exist_ok=True)

    users = []
    all_facts = []

    for profile in PROFILE_SPECS:

        user = build_user(profile)
        facts = build_facts(profile)
        cv_text = build_cv(profile, facts)

        # Validate evidence traceability
        for fact in facts:
            assert fact["evidence_quote"] in cv_text, (
                f'Missing evidence for {profile["key"]}'
            )

        users.append(user)
        all_facts.extend(facts)

        # Save synthetic CV
        cv_path = CV_DIR / f'{profile["key"]}.txt'

        cv_path.write_text(
            cv_text,
            encoding="utf-8"
        )

    # Save JSONL files
    write_jsonl(LABELS_DIR / "users.jsonl", users)
    write_jsonl(LABELS_DIR / "facts.jsonl", all_facts)

    print("\nGeneration completed.")
    print("Total users:", len(users))
    print("Total facts:", len(all_facts))
    print("Total CVs:", len(users))

    print("\nFacts by kind:")

    fact_counts = Counter(
        fact["kind"] for fact in all_facts
    )

    for kind, count in fact_counts.items():
        print(kind, count)


if __name__ == "__main__":
    main()