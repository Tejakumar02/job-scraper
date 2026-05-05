"""
agents/decision_agent.py — Makes APPLY / SKIP / MAYBE decision.
agents/cover_letter.py — Generates personalized cover letter.
"""
from __future__ import annotations
import json
import logging
import os
import re
import requests
from typing import List, Dict, Any

from config import config

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════
# Decision Agent
# ══════════════════════════════════════════════════════════════

class DecisionAgent:
    """
    Pure logic — no LLM needed. Uses configured thresholds.
    Adds human-readable reasoning for the UI.
    """
    def __init__(self):
        self.cfg = config.scoring

    def decide(
        self,
        score: float,
        breakdown: Dict,
        required_skills: List[str],
        candidate_skills: List[str],
    ) -> Dict[str, str]:
        missing = breakdown.get("missing_skills", [])
        matched = breakdown.get("matched_skills", [])

        if score >= self.cfg.apply_threshold:
            decision = "APPLY"
            reason = (
                f"Strong match ({score:.0%}). "
                f"You meet {len(matched)}/{len(required_skills)} required skills. "
                + (f"Minor gaps: {', '.join(missing[:2])}." if missing else "Full skill match!")
            )
        elif score >= self.cfg.maybe_threshold:
            decision = "MAYBE"
            reason = (
                f"Moderate match ({score:.0%}). "
                f"Missing key skills: {', '.join(missing[:3])}. "
                "Review manually before applying."
            )
        else:
            decision = "SKIP"
            reason = (
                f"Weak match ({score:.0%}). "
                f"Missing {len(missing)} required skills: {', '.join(missing[:4])}. "
                "Not recommended."
            )

        logger.info(f"[Decision] {decision} — {reason}")
        return {"decision": decision, "decision_reason": reason}


# ══════════════════════════════════════════════════════════════
# Cover Letter Agent
# ══════════════════════════════════════════════════════════════

COVER_LETTER_SYSTEM = """You are an expert cover letter writer.
You write concise, compelling cover letters that feel human — not like AI templates.
You never use the phrases: "I am writing to", "I believe", "passion", "delighted".
Respond ONLY with valid JSON."""

COVER_LETTER_PROMPT = """Write a tailored cover letter for this application.

ROLE: {job_title} at {company}
JOB SUMMARY: {job_summary}
KEY SKILLS REQUIRED: {required_skills}
CANDIDATE RESUME HIGHLIGHTS:
{resume_text}

Return ONLY this JSON structure:
{{
  "subject_line": "string (email subject for this application)",
  "opening": "string (2-3 sentences — specific hook, not generic)",
  "body": "string (2 short paragraphs — value you bring + why this company)",
  "closing": "string (1 strong closing sentence + call to action)",
  "full_text": "string (full letter joined together, ready to paste)"
}}

Rules:
- Mention the company name and role specifically
- Reference 2-3 concrete achievements from the resume
- Keep total length under 280 words
- Sound like a real senior engineer, not a cover letter bot
- No bullet points in the letter

JSON:"""


class CoverLetterAgent:
    def __init__(self):
        self.model = config.model.cover_letter_model
        self.base_url = config.model.ollama_base_url
        self.output_dir = config.output.cover_letter_output_dir
        os.makedirs(self.output_dir, exist_ok=True)

    def _call_llm(self, prompt: str) -> str:
        response = requests.post(
            f"{self.base_url}/api/chat",
            json={
                "model": self.model,
                "messages": [
                    {"role": "system", "content": COVER_LETTER_SYSTEM},
                    {"role": "user", "content": prompt},
                ],
                "stream": False,
                "options": {"temperature": 0.6, "num_predict": 2000},  # slight creativity
            },
            timeout=90,
        )
        response.raise_for_status()
        return response.json()["message"]["content"]

    def _parse_json(self, raw: str) -> dict:
        raw = re.sub(r"```(?:json)?", "", raw).strip().rstrip("`").strip()
        start = raw.find("{")
        end = raw.rfind("}") + 1
        return json.loads(raw[start:end])

    def generate(
        self,
        job_title: str,
        company: str,
        job_summary: str,
        required_skills: List[str],
        resume_text: str,
    ) -> Dict[str, Any]:
        # Trim resume to token budget
        resume_snippet = resume_text[:2500]

        prompt = COVER_LETTER_PROMPT.format(
            job_title=job_title,
            company=company,
            job_summary=job_summary,
            required_skills=", ".join(required_skills[:10]),
            resume_text=resume_snippet,
        )

        raw = self._call_llm(prompt)
        parsed = self._parse_json(raw)

        full_text = parsed.get("full_text", "")
        if not full_text:
            # Assemble from parts if full_text missing
            full_text = "\n\n".join([
                parsed.get("opening", ""),
                parsed.get("body", ""),
                parsed.get("closing", ""),
            ])

        logger.info(f"[CoverLetter] ✓ Generated for {company} | {len(full_text)} chars")
        return {
            "cover_letter_text": full_text,
            "cover_letter_subject": parsed.get("subject_line", f"Application — {job_title}"),
            "cover_letter_pdf_path": None,  # rendered separately by UI
        }
