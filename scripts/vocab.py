"""Controlled vocabularies shared by the import and build scripts.

Add new countries / themes here first; build.py rejects unknown keys so typos
can't silently create orphan filters.
"""

REGIONS = {
    "oceania": "Australia, NZ & Pacific",
    "eastasia": "East Asia",
    "southasia": "South & Southeast Asia",
    "nordic": "Nordic countries",
    "westeurope": "Western Europe & UK",
    "easteurope": "Eastern Europe & Russia",
    "northamerica": "North America",
    "latam": "Latin America & Caribbean",
    "mena": "Middle East & North Africa",
    "ssa": "Sub-Saharan Africa",
    "global": "Global / cross-cutting",
}

# ISO alpha-2 -> (name, region)
COUNTRIES = {
    "AU": ("Australia", "oceania"),
    "NZ": ("New Zealand", "oceania"),
    "WS": ("Samoa", "oceania"),
    "TO": ("Tonga", "oceania"),
    "FJ": ("Fiji", "oceania"),
    "JP": ("Japan", "eastasia"),
    "CN": ("China", "eastasia"),
    "KR": ("South Korea", "eastasia"),
    "TW": ("Taiwan", "eastasia"),
    "HK": ("Hong Kong", "eastasia"),
    "SG": ("Singapore", "southasia"),
    "ID": ("Indonesia", "southasia"),
    "IN": ("India", "southasia"),
    "LK": ("Sri Lanka", "southasia"),
    "NO": ("Norway", "nordic"),
    "DK": ("Denmark", "nordic"),
    "SE": ("Sweden", "nordic"),
    "FI": ("Finland", "nordic"),
    "IS": ("Iceland", "nordic"),
    "DE": ("Germany", "westeurope"),
    "CH": ("Switzerland", "westeurope"),
    "AT": ("Austria", "westeurope"),
    "FR": ("France", "westeurope"),
    "IT": ("Italy", "westeurope"),
    "NL": ("Netherlands", "westeurope"),
    "BE": ("Belgium", "westeurope"),
    "ES": ("Spain", "westeurope"),
    "PT": ("Portugal", "westeurope"),
    "GR": ("Greece", "westeurope"),
    "GB": ("United Kingdom", "westeurope"),
    "PL": ("Poland", "easteurope"),
    "CZ": ("Czechia", "easteurope"),
    "RU": ("Russia", "easteurope"),
    "CA": ("Canada", "northamerica"),
    "US": ("United States", "northamerica"),
    "BR": ("Brazil", "latam"),
    "CL": ("Chile", "latam"),
    "AR": ("Argentina", "latam"),
    "PE": ("Peru", "latam"),
    "JM": ("Jamaica", "latam"),
    "IL": ("Israel", "mena"),
    "IR": ("Iran", "mena"),
    "YE": ("Yemen", "mena"),
    "ET": ("Ethiopia", "ssa"),
    "ZA": ("South Africa", "ssa"),
    "NG": ("Nigeria", "ssa"),
    "GH": ("Ghana", "ssa"),
    "KE": ("Kenya", "ssa"),
    "ZW": ("Zimbabwe", "ssa"),
    "RW": ("Rwanda", "ssa"),
    "SL": ("Sierra Leone", "ssa"),
    "SD": ("Sudan", "ssa"),
    "UG": ("Uganda", "ssa"),
    "LR": ("Liberia", "ssa"),
    "CD": ("DR Congo", "ssa"),
    "CI": ("Côte d'Ivoire", "ssa"),
}

THEMES = {
    "psychopharm": "Psychopharmacology",
    "clozapine": "Clozapine",
    "pgx": "Pharmacogenomics & ancestry",
    "mood": "Mood disorders",
    "diagnosis": "Diagnosis & phenomenology",
    "culture": "Culture & idioms of distress",
    "indigenous": "Indigenous & First Nations",
    "service": "Service models",
    "community": "Community & deinstitutionalisation",
    "coercion": "Coercion & restrictive practice",
    "task-shifting": "Task-shifting & primary care",
    "psychotherapy": "Psychological therapies",
    "physical": "ECT & chronotherapy",
    "early-psychosis": "Early psychosis",
    "substance": "Substance use",
    "organic": "Neuropsychiatry & medical mimics",
    "suicide": "Suicide prevention",
    "policy": "Law, policy & funding",
    "family": "Family & carers",
    "clinical-skills": "Bedside craft",
}

# Ordered roughly from strongest to weakest design. This records what kind of
# evidence the item *claims*; it is not a verified GRADE rating.
EVIDENCE = {
    "rct": "Randomised trial",
    "meta": "Meta-analysis / review",
    "registry": "Registry / cohort / population data",
    "evaluation": "Service evaluation / audit / case series",
    "guideline": "Guideline / regulation / consensus",
    "qualitative": "Qualitative / ethnographic / historical",
    "practice": "Described practice (no outcomes cited)",
    "heuristic": "Clinical heuristic",
}

TYPES = {
    "practice-point": ("PP", "Practice point"),
    "pearl": ("CP", "Clinical pearl"),
    "pitfall": ("PF", "Pitfall"),
}

VERIFICATION = {
    "unverified": "Not yet checked against primary source",
    "partial": "Some claims checked",
    "verified": "Checked against primary source(s)",
    "disputed": "Primary source does not support a claim",
    "candidate": "Overnight pipeline item: quotes checked word for word against the source, included on review; summary not independently verified",
}
