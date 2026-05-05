"""
pipeline/graph.py — LangGraph state machine connecting all agents.

Flow:
  scrape → analyze → select_resume → generate_resume → score → decide
                                                                   ↓
                                                    APPLY → cover_letter → output
                                                    SKIP  → log_skip → end
                                                    MAYBE → flag_for_review → end
"""
from __future__ import annotations
from typing import TypedDict, Optional, List, Annotated
import operator
import logging

from langgraph.graph import StateGraph, END

from agents.job_analyzer import JobAnalyzerAgent
from agents.resume_selector import ResumeSelectorAgent
from agents.resume_generator import ResumeGeneratorAgent
from agents.decision_agent import DecisionAgent, CoverLetterAgent
# from agents.cover_letter import CoverLetterAgent
from scoring.matcher import MatchScorer
from db.models import DatabaseManager
from agents.decision_agent import CoverLetterAgent  # ✅

logger = logging.getLogger(__name__)


# ── State Schema ──────────────────────────────────────────────────────────────

class PipelineState(TypedDict):
    """Shared state passed between all nodes in the graph."""
    # Input
    job_url: str
    job_raw_text: str

    # After Job Analyzer
    job_title: str
    company: str
    required_skills: List[str]
    nice_to_have_skills: List[str]
    experience_years: int
    job_keywords: List[str]
    job_summary: str

    # After Resume Selector
    selected_experience_ids: List[str]
    selected_project_ids: List[str]
    selected_skills: List[str]

    # After Resume Generator
    tailored_resume_text: str
    tailored_resume_html: str
    tailored_resume_pdf_path: Optional[str]

    # After Scoring
    match_score: float
    score_breakdown: dict

    # After Decision
    decision: str   # "APPLY" | "SKIP" | "MAYBE"
    decision_reason: str

    # After Cover Letter (if APPLY)
    cover_letter_text: Optional[str]
    cover_letter_pdf_path: Optional[str]

    # Meta
    errors: Annotated[List[str], operator.add]
    job_id: Optional[int]


# ── Agent Instances ───────────────────────────────────────────────────────────

analyzer = JobAnalyzerAgent()
selector = ResumeSelectorAgent()
generator = ResumeGeneratorAgent()
scorer = MatchScorer()
decider = DecisionAgent()
cover_letter_gen = CoverLetterAgent()
db = DatabaseManager()


# ── Node Functions ────────────────────────────────────────────────────────────

def analyze_job(state: PipelineState) -> PipelineState:
    logger.info(f"[Analyzer] Processing: {state['job_url']}")
    try:
        result = analyzer.analyze(state["job_raw_text"])
        return {**state, **result}
    except Exception as e:
        logger.error(f"[Analyzer] Failed: {e}")
        # ✅ Add safe defaults so pipeline doesn't crash downstream
        return {
            **state,
            "job_title": "Unknown Role",
            "company": "Unknown Company",
            "required_skills": [],
            "nice_to_have_skills": [],
            "experience_years": 0,
            "job_keywords": [],
            "job_summary": "",
            "seniority": "unknown",
            "remote_type": "unknown",
            "errors": state.get("errors", []) + [f"Analyzer error: {e}"],
        }


def select_resume_sections(state: PipelineState) -> PipelineState:
    """Pick the best sections from master resume for this JD."""
    logger.info(f"[Selector] Selecting sections for: {state['job_title']}")
    try:
        result = selector.select(
            required_skills=state["required_skills"],
            keywords=state["job_keywords"],
            experience_years=state["experience_years"],
        )
        return {**state, **result}
    except Exception as e:
        logger.error(f"[Selector] Failed: {e}")
        return {**state, "errors": [f"Selector error: {e}"]}


def generate_resume(state: PipelineState) -> PipelineState:
    """Rewrite selected sections, tailored to this specific JD."""
    logger.info(f"[Generator] Generating tailored resume")
    try:
        result = generator.generate(
            job_summary=state["job_summary"],
            required_skills=state["required_skills"],
            selected_experience_ids=state["selected_experience_ids"],
            selected_project_ids=state["selected_project_ids"],
            selected_skills=state["selected_skills"],
        )
        return {**state, **result}
    except Exception as e:
        logger.error(f"[Generator] Failed: {e}")
        return {**state, "errors": [f"Generator error: {e}"]}


def score_match(state: PipelineState) -> PipelineState:
    logger.info(f"[Scorer] Computing match score")
    try:
        score, breakdown = scorer.score(
            job_text=state["job_raw_text"],
            resume_text=state.get("tailored_resume_text", ""),
            required_skills=state.get("required_skills", []),
            candidate_skills=state.get("selected_skills", []),
        )
        return {**state, "match_score": score, "score_breakdown": breakdown}
    except Exception as e:
        logger.error(f"[Scorer] Failed: {e}")
        return {
            **state,
            "match_score": 0.0,
            "score_breakdown": {
                "total": 0.0,
                "skill_overlap": 0.0,
                "semantic_similarity": 0.0,
                "experience_keyword": 0.0,
                "matched_skills": [],
                "missing_skills": state.get("required_skills", []),
            },
            "errors": state.get("errors", []) + [f"Scorer error: {e}"],
        }


def make_decision(state: PipelineState) -> PipelineState:
    logger.info(f"[Decision] Score={state.get('match_score', 0):.2f}")
    result = decider.decide(
        score=state.get("match_score", 0.0),
        breakdown=state.get("score_breakdown", {}),
        required_skills=state.get("required_skills", []),
        candidate_skills=state.get("selected_skills", []),
    )
    job_id = db.save_job({
        "url": state.get("job_url", ""),
        "title": state.get("job_title", ""),
        "company": state.get("company", ""),
        "score": state.get("match_score", 0.0),
        "decision": result["decision"],
        "reason": result["decision_reason"],
    })
    return {**state, **result, "job_id": job_id}

def generate_cover_letter(state: PipelineState) -> PipelineState:
    """Generate personalized cover letter (only if APPLY)."""
    logger.info(f"[CoverLetter] Generating for {state['company']}")
    try:
        result = cover_letter_gen.generate(
            job_title=state["job_title"],
            company=state["company"],
            job_summary=state["job_summary"],
            required_skills=state["required_skills"],
            resume_text=state["tailored_resume_text"],
        )
        return {**state, **result}
    except Exception as e:
        logger.error(f"[CoverLetter] Failed: {e}")
        return {**state, "errors": [f"CoverLetter error: {e}"]}


def log_skip(state: PipelineState) -> PipelineState:
    logger.info(f"[Decision] SKIP — {state['company']} — score={state['match_score']:.2f}")
    return state


def flag_for_review(state: PipelineState) -> PipelineState:
    logger.info(f"[Decision] MAYBE — {state['company']} — flagged for manual review")
    db.update_job_status(state["job_id"], "REVIEW")
    return state


# ── Routing ───────────────────────────────────────────────────────────────────

def route_decision(state: PipelineState) -> str:
    decision = state.get("decision", "SKIP")
    if decision == "APPLY":
        return "generate_cover_letter"
    elif decision == "MAYBE":
        return "flag_for_review"
    else:
        return "log_skip"


# ── Build Graph ───────────────────────────────────────────────────────────────

def build_pipeline() -> StateGraph:
    graph = StateGraph(PipelineState)

    # Add nodes
    graph.add_node("analyze_job", analyze_job)
    graph.add_node("select_resume_sections", select_resume_sections)
    graph.add_node("generate_resume", generate_resume)
    graph.add_node("score_match", score_match)
    graph.add_node("make_decision", make_decision)
    graph.add_node("generate_cover_letter", generate_cover_letter)
    graph.add_node("log_skip", log_skip)
    graph.add_node("flag_for_review", flag_for_review)

    # Linear flow
    graph.set_entry_point("analyze_job")
    graph.add_edge("analyze_job", "select_resume_sections")
    graph.add_edge("select_resume_sections", "generate_resume")
    graph.add_edge("generate_resume", "score_match")
    graph.add_edge("score_match", "make_decision")

    # Conditional routing after decision
    graph.add_conditional_edges(
        "make_decision",
        route_decision,
        {
            "generate_cover_letter": "generate_cover_letter",
            "flag_for_review": "flag_for_review",
            "log_skip": "log_skip",
        }
    )

    # Terminal edges
    graph.add_edge("generate_cover_letter", END)
    graph.add_edge("flag_for_review", END)
    graph.add_edge("log_skip", END)

    return graph.compile()


# Compiled pipeline — import and call this
pipeline = build_pipeline()
