"""
agents/resume_selector.py — Picks the most relevant sections from master resume.

Strategy:
  1. Load master_resume.yaml
  2. Score each experience/project by tag overlap with required_skills + keywords
  3. Return the top N experiences and projects by relevance score
  No LLM needed here — pure deterministic scoring keeps it fast and predictable.
"""
from __future__ import annotations
import logging
from typing import List, Dict, Any

import yaml

from config import config

logger = logging.getLogger(__name__)


class ResumeSelectorAgent:
    def __init__(self):
        self.master = self._load_master()

    def _load_master(self) -> dict:
        with open(config.master_resume_path, "r") as f:
            return yaml.safe_load(f)

    def select(
        self,
        required_skills: List[str],
        keywords: List[str],
        experience_years: int,
        max_experiences: int = 3,
        max_projects: int = 2,
    ) -> Dict[str, Any]:
        """
        Returns:
          selected_experience_ids: list of experience IDs (from master resume)
          selected_project_ids:    list of project IDs
          selected_skills:         filtered/ordered skill list relevant to JD
        """
        target_terms = set(required_skills + keywords)
        target_terms = {t.lower() for t in target_terms}

        # Score experiences
        scored_exp = []
        for exp in self.master.get("experience", []):
            score = self._tag_overlap_score(exp.get("tags", []), target_terms)
            scored_exp.append((score, exp["id"]))
        scored_exp.sort(reverse=True)

        # Score projects
        scored_proj = []
        for proj in self.master.get("projects", []):
            score = self._tag_overlap_score(proj.get("tags", []), target_terms)
            scored_proj.append((score, proj["id"]))
        scored_proj.sort(reverse=True)

        # Filter skills — keep only ones relevant to JD (union of required + master skills)
        all_candidate_skills = []
        for category, skills in self.master.get("skills", {}).items():
            for skill in skills:
                if skill.lower() in target_terms:
                    all_candidate_skills.append(skill)

        # If too few matched, pad with general skills
        if len(all_candidate_skills) < 6:
            for category, skills in self.master.get("skills", {}).items():
                for skill in skills:
                    if skill not in all_candidate_skills:
                        all_candidate_skills.append(skill)
                if len(all_candidate_skills) >= 12:
                    break

        selected = {
            "selected_experience_ids": [id for _, id in scored_exp[:max_experiences]],
            "selected_project_ids": [id for _, id in scored_proj[:max_projects]],
            "selected_skills": all_candidate_skills[:15],
        }

        logger.info(
            f"[Selector] ✓ Experiences: {selected['selected_experience_ids']} | "
            f"Projects: {selected['selected_project_ids']} | "
            f"Skills: {len(selected['selected_skills'])}"
        )
        return selected

    @staticmethod
    def _tag_overlap_score(tags: List[str], target_terms: set) -> float:
        """Jaccard-like score between experience tags and JD target terms."""
        if not tags or not target_terms:
            return 0.0
        tag_set = {t.lower() for t in tags}
        intersection = tag_set & target_terms
        return len(intersection) / len(tag_set | target_terms)

    def get_experience_by_id(self, exp_id: str) -> dict | None:
        for exp in self.master.get("experience", []):
            if exp["id"] == exp_id:
                return exp
        return None

    def get_project_by_id(self, proj_id: str) -> dict | None:
        for proj in self.master.get("projects", []):
            if proj["id"] == proj_id:
                return proj
        return None
