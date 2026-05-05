"""
agents/job_analyzer.py — Extracts structured requirements from raw JD text.

Uses a local Ollama model to parse:
  - Required skills, nice-to-have skills
  - Experience level / years
  - Keywords for resume targeting
  - A clean summary of the role
"""
import json
import logging
import re
from typing import Dict, Any

import requests

from config import config

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are an expert job description analyzer.
Your job is to extract structured information from job postings.
Always respond with valid JSON only — no preamble, no markdown, no explanation."""

ANALYSIS_PROMPT = """Analyze this job description and extract:

1. job_title (string)
2. company (string — infer from context if not explicit)
3. required_skills (list of strings — must-have technical skills)
4. nice_to_have_skills (list of strings — preferred but not required)
5. experience_years (integer — minimum years required; 0 if not specified)
6. job_keywords (list of 10-15 keywords most important for ATS matching)
7. job_summary (2-3 sentence plain-English summary of the role)
8. seniority (string — "junior" | "mid" | "senior" | "lead" | "staff" | "unknown")
9. remote_type (string — "remote" | "hybrid" | "onsite" | "unknown")

Respond with ONLY a JSON object. No markdown, no explanation.

Job Description:
---
{job_text}
---

JSON:"""


class JobAnalyzerAgent:
    def __init__(self):
        self.model = config.model.analyzer_model
        self.base_url = config.model.ollama_base_url
        self.temperature = config.model.temperature

    def _call_llm(self, prompt: str) -> str:
        """Call local Ollama model."""
        response = requests.post(
            f"{self.base_url}/api/chat",
            json={
                "model": self.model,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
                "stream": False,
                "options": {
                    "temperature": self.temperature,
                    "num_predict": config.model.max_tokens,
                },
            },
            timeout=360,
        )
        response.raise_for_status()
        return response.json()["message"]["content"]

    def _parse_json(self, raw: str) -> dict:
        """Robustly extract JSON from LLM response."""
        # Strip markdown code fences if present
        raw = re.sub(r"```(?:json)?", "", raw).strip().rstrip("`").strip()
        # Find first { to last }
        start = raw.find("{")
        end = raw.rfind("}") + 1
        if start == -1 or end == 0:
            raise ValueError(f"No JSON found in response: {raw[:200]}")
        return json.loads(raw[start:end])

    def analyze(self, job_text: str) -> Dict[str, Any]:
        """
        Main method. Returns a dict that maps directly into PipelineState.
        """
        if not job_text or len(job_text.strip()) < 50:
            raise ValueError("Job text too short to analyze")

        prompt = ANALYSIS_PROMPT.format(job_text=job_text[:6000])  # token safety
        raw = self._call_llm(prompt)
        parsed = self._parse_json(raw)

        # Validate and normalize
        result = {
            "job_title": parsed.get("job_title", "Unknown Role"),
            "company": parsed.get("company", "Unknown Company"),
            "required_skills": self._clean_list(parsed.get("required_skills", [])),
            "nice_to_have_skills": self._clean_list(parsed.get("nice_to_have_skills", [])),
            "experience_years": int(parsed.get("experience_years", 0)),
            "job_keywords": self._clean_list(parsed.get("job_keywords", [])),
            "job_summary": parsed.get("job_summary", ""),
            "seniority": parsed.get("seniority", "unknown"),
            "remote_type": parsed.get("remote_type", "unknown"),
        }

        logger.info(
            f"[Analyzer] ✓ {result['job_title']} @ {result['company']} | "
            f"Skills: {len(result['required_skills'])} | "
            f"Level: {result['seniority']}"
        )
        return result

    @staticmethod
    def _clean_list(items: list) -> list:
        """Normalize skill lists — lowercase, strip whitespace, deduplicate."""
        seen = set()
        cleaned = []
        for item in items:
            item = str(item).strip().lower()
            if item and item not in seen:
                seen.add(item)
                cleaned.append(item)
        return cleaned
