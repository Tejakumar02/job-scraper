"""
scoring/matcher.py — Match scoring between tailored resume and JD.

Three-component weighted score:
  1. Skill overlap    (0.45) — exact/fuzzy match of required skills
  2. Semantic score   (0.35) — TF-IDF cosine similarity of full texts
  3. Experience score (0.20) — keyword presence in experience bullets

Final score is in [0, 1]. Thresholds defined in config.py.
"""
from __future__ import annotations
import logging
from typing import List, Tuple, Dict

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from config import config

logger = logging.getLogger(__name__)


class MatchScorer:
    def __init__(self):
        self.cfg = config.scoring
        self._vectorizer = TfidfVectorizer(
            stop_words="english",
            ngram_range=(1, 2),    # unigrams + bigrams catch "machine learning"
            max_features=5000,
            sublinear_tf=True,
        )

    def score(
        self,
        job_text: str,
        resume_text: str,
        required_skills: List[str],
        candidate_skills: List[str],
    ) -> Tuple[float, Dict]:
        """
        Returns:
          total_score: float in [0, 1]
          breakdown:   dict with component scores for UI display
        """
        skill_score = self._skill_overlap(required_skills, candidate_skills)
        semantic_score = self._semantic_similarity(job_text, resume_text)
        experience_score = self._keyword_presence(required_skills, resume_text)

        total = (
            self.cfg.skill_weight * skill_score +
            self.cfg.semantic_weight * semantic_score +
            self.cfg.experience_weight * experience_score
        )
        total = round(min(total, 1.0), 4)

        breakdown = {
            "total": total,
            "skill_overlap": round(skill_score, 4),
            "semantic_similarity": round(semantic_score, 4),
            "experience_keyword": round(experience_score, 4),
            "matched_skills": self._matched_skills(required_skills, candidate_skills),
            "missing_skills": self._missing_skills(required_skills, candidate_skills),
        }

        logger.info(
            f"[Scorer] total={total:.3f} | "
            f"skill={skill_score:.3f} | "
            f"semantic={semantic_score:.3f} | "
            f"exp={experience_score:.3f}"
        )
        return total, breakdown

    # ── Component Scorers ──────────────────────────────────────────────────────

    def _skill_overlap(self, required: List[str], candidate: List[str]) -> float:
        """Percentage of required skills found in candidate skills."""
        if not required:
            return 1.0
        req_set = {s.lower() for s in required}
        cand_set = {s.lower() for s in candidate}
        # Direct + substring match (catches "postgresql" in "postgres")
        matched = sum(
            1 for r in req_set
            if r in cand_set or any(r in c or c in r for c in cand_set)
        )
        return matched / len(req_set)

    def _semantic_similarity(self, job_text: str, resume_text: str) -> float:
        """TF-IDF cosine similarity between JD and resume."""
        try:
            matrix = self._vectorizer.fit_transform([job_text, resume_text])
            sim = cosine_similarity(matrix[0:1], matrix[1:2])[0][0]
            return float(sim)
        except Exception as e:
            logger.warning(f"[Scorer] Semantic similarity failed: {e}")
            return 0.0

    def _keyword_presence(self, required_skills: List[str], resume_text: str) -> float:
        """How many required skills appear anywhere in resume text."""
        if not required_skills:
            return 1.0
        resume_lower = resume_text.lower()
        hits = sum(1 for skill in required_skills if skill.lower() in resume_lower)
        return hits / len(required_skills)

    # ── Helpers ────────────────────────────────────────────────────────────────

    def _matched_skills(self, required: List[str], candidate: List[str]) -> List[str]:
        req_set = {s.lower() for s in required}
        cand_set = {s.lower() for s in candidate}
        return [r for r in required if r.lower() in cand_set or
                any(r.lower() in c or c in r.lower() for c in cand_set)]

    def _missing_skills(self, required: List[str], candidate: List[str]) -> List[str]:
        matched = set(s.lower() for s in self._matched_skills(required, candidate))
        return [r for r in required if r.lower() not in matched]
