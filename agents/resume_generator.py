"""
agents/resume_generator.py — Rewrites and tailors the selected resume sections.

The LLM does 3 things:
  1. Rewrites the professional summary to match the JD
  2. Polishes bullet points to emphasize JD-relevant impact
  3. Orders skills to front-load matches

Output: clean text (for scoring) + HTML (for PDF rendering)
"""
from __future__ import annotations
import json
import logging
import re
from typing import List, Dict, Any

import requests
import yaml

from config import config
from agents.resume_selector import ResumeSelectorAgent

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are an expert resume writer specializing in ATS optimization.
You write punchy, metrics-driven bullet points and tight professional summaries.
Respond ONLY with valid JSON. No preamble, no markdown fences."""

REWRITE_PROMPT = """You are tailoring a candidate's resume for a specific job.

JOB SUMMARY:
{job_summary}

REQUIRED SKILLS:
{required_skills}

CANDIDATE EXPERIENCE TO INCLUDE:
{experience_json}

PROJECTS TO INCLUDE:
{projects_json}

CANDIDATE SKILLS (ordered by relevance):
{skills}

MASTER RESUME SUMMARY:
{base_summary}

Tasks:
1. Write a 2-3 sentence "professional_summary" tailored to this specific role
2. For each experience, rewrite bullets to emphasize relevance to the JD — keep numbers/metrics, improve keyword density
3. Return the result as JSON with this exact structure:

{{
  "professional_summary": "string",
  "experience": [
    {{
      "id": "string",
      "title": "string",
      "company": "string",
      "start": "string",
      "end": "string",
      "bullets": ["string", ...]
    }}
  ],
  "projects": [
    {{
      "id": "string",
      "title": "string",
      "url": "string",
      "bullets": ["string", ...]
    }}
  ]
}}

Rules:
- Keep every metric and number from the original
- Each bullet MUST start with a strong action verb
- Max 4 bullets per experience
- No fluff — every word earns its place
- Mirror JD language naturally (don't stuff keywords awkwardly)

JSON:"""


class ResumeGeneratorAgent:
    def __init__(self):
        self.model = config.model.resume_model
        self.base_url = config.model.ollama_base_url
        self.selector = ResumeSelectorAgent()
        self.master = self._load_master()

    def _load_master(self) -> dict:
        with open(config.master_resume_path, "r") as f:
            return yaml.safe_load(f)

    def _call_llm(self, prompt: str) -> str:
        response = requests.post(
            f"{self.base_url}/api/chat",
            json={
                "model": self.model,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
                "stream": False,
                "options": {"temperature": config.model.temperature, "num_predict": 3000},
            },
            timeout=420,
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
        job_summary: str,
        required_skills: List[str],
        selected_experience_ids: List[str],
        selected_project_ids: List[str],
        selected_skills: List[str],
    ) -> Dict[str, Any]:
        """Generate a tailored resume. Returns text + HTML."""
        # Gather selected sections from master
        experiences = [
            self.selector.get_experience_by_id(eid)
            for eid in selected_experience_ids
            if self.selector.get_experience_by_id(eid)
        ]
        projects = [
            self.selector.get_project_by_id(pid)
            for pid in selected_project_ids
            if self.selector.get_project_by_id(pid)
        ]

        prompt = REWRITE_PROMPT.format(
            job_summary=job_summary,
            required_skills=", ".join(required_skills),
            experience_json=json.dumps(experiences, indent=2),
            projects_json=json.dumps(projects, indent=2),
            skills=", ".join(selected_skills),
            base_summary=self.master.get("summary", {}).get("default", ""),
        )

        raw = self._call_llm(prompt)
        tailored = self._parse_json(raw)

        # Build plain text for scoring
        resume_text = self._to_text(tailored, selected_skills)
        # Build HTML for PDF rendering
        resume_html = self._to_html(tailored, selected_skills)

        logger.info("[Generator] ✓ Resume generated")
        return {
            "tailored_resume_text": resume_text,
            "tailored_resume_html": resume_html,
        }

    def _to_text(self, tailored: dict, skills: List[str]) -> str:
        """Convert tailored dict to plain text for scoring."""
        lines = []
        lines.append(self.master["contact"]["name"])
        lines.append(tailored.get("professional_summary", ""))
        lines.append("SKILLS: " + ", ".join(skills))
        for exp in tailored.get("experience", []):
            lines.append(f"{exp['title']} at {exp['company']} ({exp['start']} - {exp['end']})")
            for b in exp.get("bullets", []):
                lines.append(f"  • {b}")
        for proj in tailored.get("projects", []):
            lines.append(f"Project: {proj['title']}")
            for b in proj.get("bullets", []):
                lines.append(f"  • {b}")
        return "\n".join(lines)

    def _to_html(self, tailored: dict, skills: List[str]) -> str:
        """Convert tailored dict to HTML (used for PDF rendering via WeasyPrint)."""
        contact = self.master["contact"]
        edu = self.master.get("education", [{}])[0]
        certs = self.master.get("certifications", [])

        exp_html = ""
        for exp in tailored.get("experience", []):
            bullets = "".join(f"<li>{b}</li>" for b in exp.get("bullets", []))
            exp_html += f"""
            <div class="exp-item">
              <div class="exp-header">
                <strong>{exp['title']}</strong>
                <span class="company">{exp['company']}</span>
                <span class="dates">{exp['start']} — {exp['end']}</span>
              </div>
              <ul>{bullets}</ul>
            </div>"""

        proj_html = ""
        for proj in tailored.get("projects", []):
            bullets = "".join(f"<li>{b}</li>" for b in proj.get("bullets", []))
            proj_html += f"""
            <div class="proj-item">
              <strong>{proj['title']}</strong>
              <ul>{bullets}</ul>
            </div>"""

        skills_html = " · ".join(skills)
        certs_html = "".join(f"<li>{c}</li>" for c in certs)

        return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<style>
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}
  body {{ font-family: 'Georgia', serif; font-size: 11pt; color: #1a1a1a; padding: 40px 48px; max-width: 800px; margin: 0 auto; }}
  h1 {{ font-size: 22pt; letter-spacing: -0.5px; margin-bottom: 4px; }}
  .contact {{ font-size: 9pt; color: #555; margin-bottom: 16px; }}
  .contact a {{ color: #2563eb; text-decoration: none; }}
  .summary {{ font-size: 10.5pt; line-height: 1.6; margin-bottom: 20px; border-left: 3px solid #2563eb; padding-left: 12px; color: #333; }}
  h2 {{ font-size: 11pt; text-transform: uppercase; letter-spacing: 1.5px; color: #2563eb; border-bottom: 0.5px solid #ddd; padding-bottom: 4px; margin: 20px 0 12px; }}
  .skills {{ font-size: 10pt; line-height: 1.8; color: #333; }}
  .exp-header {{ display: flex; gap: 8px; align-items: baseline; margin-bottom: 4px; flex-wrap: wrap; }}
  .exp-header strong {{ font-size: 10.5pt; }}
  .company {{ color: #555; font-size: 10pt; }}
  .dates {{ color: #888; font-size: 9.5pt; margin-left: auto; }}
  ul {{ margin-left: 18px; }}
  li {{ font-size: 10pt; line-height: 1.6; margin-bottom: 2px; }}
  .exp-item, .proj-item {{ margin-bottom: 14px; }}
</style>
</head>
<body>
  <h1>{contact['name']}</h1>
  <div class="contact">
    {contact['email']} · {contact['phone']} · {contact['location']} ·
    <a href="https://{contact['linkedin']}">{contact['linkedin']}</a> ·
    <a href="https://{contact['github']}">{contact['github']}</a>
  </div>
  <div class="summary">{tailored.get('professional_summary', '')}</div>

  <h2>Skills</h2>
  <div class="skills">{skills_html}</div>

  <h2>Experience</h2>
  {exp_html}

  <h2>Projects</h2>
  {proj_html}

  <h2>Education</h2>
  <div class="exp-item">
    <strong>{edu.get('degree', '')}</strong> — {edu.get('institution', '')} ({edu.get('year', '')})
  </div>

  <h2>Certifications</h2>
  <ul>{certs_html}</ul>
</body>
</html>"""
