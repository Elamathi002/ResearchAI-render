from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db.models import Template

DEFAULT_TEMPLATES = [
    {
        "slug": "research-paper-summary",
        "name": "Research Paper Summary",
        "category": "Reading & Synthesis",
        "description": "Structured 13-part breakdown covering problem, methods, datasets, results, and limitations.",
        "sections": [
            "Citation & Metadata",
            "Research Problem",
            "Objectives & Hypotheses",
            "Methodology & Algorithms",
            "Datasets & Experimental Setup",
            "Key Findings & Results",
            "Limitations & Future Scope",
        ],
    },
    {
        "slug": "literature-review",
        "name": "Literature Review",
        "category": "Literature Synthesis",
        "description": "Thematic synthesis organizing existing studies, consensus, debates, and open gaps.",
        "sections": [
            "Scope & Inclusion Criteria",
            "Thematic Overview",
            "Methodological Trends",
            "Conflicting Findings",
            "Identified Research Gaps",
            "Verified References",
        ],
    },
    {
        "slug": "research-proposal",
        "name": "Research Proposal",
        "category": "Planning",
        "description": "Formal academic proposal outline for grant, thesis, or ethics committee review.",
        "sections": [
            "Title & Abstract",
            "Problem Statement",
            "Research Questions & Objectives",
            "Literature Grounding",
            "Proposed Methodology",
            "Expected Contributions & Timeline",
        ],
    },
    {
        "slug": "problem-statement",
        "name": "Problem Statement",
        "category": "Formulation",
        "description": "Concise framing of the real-world and scholarly problem, stakes, and boundary.",
        "sections": ["Context & Background", "Core Gap or Tension", "Scope & Constraints", "Significance"],
    },
    {
        "slug": "objectives",
        "name": "Research Objectives",
        "category": "Formulation",
        "description": "Primary and secondary SMART academic objectives mapped to evaluation criteria.",
        "sections": ["Primary Objective", "Specific Objectives", "Measurable Outcomes", "Alignment with Research Gap"],
    },
    {
        "slug": "research-questions",
        "name": "Research Questions",
        "category": "Formulation",
        "description": "Structured hierarchy of central and sub-research questions with operational definitions.",
        "sections": ["Central Research Question", "Sub-Questions", "Operational Variables", "Required Evidence"],
    },
    {
        "slug": "hypothesis",
        "name": "Hypothesis Framework",
        "category": "Experimental Design",
        "description": "Null and alternative hypotheses with falsification criteria and variables.",
        "sections": ["Theoretical Rationale", "Null Hypothesis (H0)", "Alternative Hypotheses (H1+)", "Variables & Controls"],
    },
    {
        "slug": "methodology",
        "name": "Methodology Design",
        "category": "Experimental Design",
        "description": "Reproducible study design, sampling, instruments, baselines, and statistical plan.",
        "sections": ["Study Design", "Data Sources & Sampling", "Models / Instruments", "Evaluation Metrics", "Validity Threats"],
    },
    {
        "slug": "paper-comparison",
        "name": "Paper Comparison Matrix",
        "category": "Analysis",
        "description": "Side-by-side matrix comparing methods, datasets, metrics, strengths, and weaknesses.",
        "sections": ["Studies Included", "Methodological Comparison", "Dataset & Benchmark Matrix", "Strengths & Limitations"],
    },
    {
        "slug": "research-gap-analysis",
        "name": "Research Gap Analysis",
        "category": "Analysis",
        "description": "Evidence-backed catalog of author-reported limitations and underexplored directions.",
        "sections": ["Author-Reported Limitations", "Missing Experiments", "Dataset Gaps", "Candidate Research Directions"],
    },
    {
        "slug": "systematic-literature-review",
        "name": "Systematic Literature Review (PRISMA)",
        "category": "Literature Synthesis",
        "description": "PRISMA-aligned protocol covering database queries, screening, and quality appraisal.",
        "sections": ["Search Databases & Strings", "Screening & Eligibility", "Quality Assessment", "Synthesis Matrix"],
    },
    {
        "slug": "research-report",
        "name": "Academic Research Report",
        "category": "Reporting",
        "description": "Comprehensive technical report combining findings, visual evidence, and references.",
        "sections": ["Executive Summary", "Background", "Methodology", "Results & Analysis", "Conclusions & Recommendations"],
    },
    {
        "slug": "thesis-outline",
        "name": "Thesis / Dissertation Outline",
        "category": "Planning",
        "description": "Chapter-by-chapter blueprint for Master's or PhD dissertation manuscripts.",
        "sections": ["Chapter 1: Introduction", "Chapter 2: Literature Review", "Chapter 3: Methodology", "Chapter 4: Results", "Chapter 5: Discussion & Conclusion"],
    },
    {
        "slug": "conference-paper",
        "name": "Conference Paper Blueprint",
        "category": "Publishing",
        "description": "Structured 8-page conference submission outline (IMRaD + ablation & ethics).",
        "sections": ["Abstract", "Introduction & Contributions", "Related Work", "Method", "Experiments & Ablations", "Conclusion"],
    },
]


def seed_default_templates(db: Session) -> None:
    existing_slugs = set(db.scalars(select(Template.slug)).all())
    added = False
    for tpl in DEFAULT_TEMPLATES:
        if tpl["slug"] in existing_slugs:
            continue
        db.add(
            Template(
                slug=tpl["slug"],
                name=tpl["name"],
                category=tpl["category"],
                description=tpl["description"],
                structure_json={
                    "sections": [{"heading": s, "content": ""} for s in tpl["sections"]]
                },
            )
        )
        added = True
    if added:
        db.commit()
