"""
config.py — Central configuration for the Job Scraper pipeline.
Edit this file to tune thresholds, switch models, or add job sources.
"""
from dataclasses import dataclass, field
from typing import List


@dataclass
class ModelConfig:
    # Ollama model names — must be pulled first: `ollama pull mistral`
    analyzer_model: str = "mistral"          # Job analysis, fast
    resume_model: str = "llama3.1"           # Resume generation, better quality
    cover_letter_model: str = "llama3.1"     # Cover letter, quality matters
    decision_model: str = "mistral"          # Decision logic, fast
    ollama_base_url: str = "http://localhost:11434"
    temperature: float = 0.3                 # Low = more consistent output
    max_tokens: int = 2048


@dataclass
class ScoringConfig:
    apply_threshold: float = 0.72      # Score >= this → APPLY
    maybe_threshold: float = 0.50      # Score >= this → MAYBE (else SKIP)
    skill_weight: float = 0.45         # Weight of skill match in total score
    semantic_weight: float = 0.35      # Weight of semantic similarity
    experience_weight: float = 0.20    # Weight of experience match


@dataclass
class ScraperConfig:
    sites: List[str] = field(default_factory=lambda: [
        "linkedin",
        "indeed",
        "glassdoor",
        "remoteok",
        "wellfound"   # AngelList for startups
    ])
    max_jobs_per_site: int = 20
    request_delay_seconds: float = 2.5   # Be polite — avoid bans
    headless: bool = True
    timeout_ms: int = 30_000
    user_agent: str = (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )


@dataclass
class DatabaseConfig:
    path: str = "data/jobs.db"


@dataclass
class OutputConfig:
    resume_output_dir: str = "output/resumes"
    cover_letter_output_dir: str = "output/cover_letters"
    resume_template: str = "templates/resume_template.html"
    cover_letter_template: str = "templates/cover_letter_template.html"


@dataclass
class AppConfig:
    model: ModelConfig = field(default_factory=ModelConfig)
    scoring: ScoringConfig = field(default_factory=ScoringConfig)
    scraper: ScraperConfig = field(default_factory=ScraperConfig)
    database: DatabaseConfig = field(default_factory=DatabaseConfig)
    output: OutputConfig = field(default_factory=OutputConfig)
    master_resume_path: str = "resume/master_resume.yaml"
    log_level: str = "INFO"


# Singleton
config = AppConfig()
