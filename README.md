# Job Scraper — AI Agent Pipeline
**Zero cost. 100% open-source. Runs locally.**

## Prerequisites
- Python 3.11+
- [Ollama](https://ollama.ai) installed and running

## Quick Start

### 1. Install Ollama + Pull Models
```bash
# Install Ollama (Mac/Linux)
curl -fsSL https://ollama.ai/install.sh | sh

# Pull models (one-time, ~8GB total)
ollama pull mistral        # fast, for analysis & decisions
ollama pull llama3.1       # quality, for resume generation
```

### 2. Clone & Install
```bash
git clone https://github.com/Tejakumar02/job-scraper
cd job-scraper

python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate

pip install -r requirements.txt
playwright install chromium  # for JS-rendered job pages
```

### 3. Edit Your Master Resume
```bash
# Edit resume/master_resume.yaml with your actual experience
nano resume/master_resume.yaml
```

### 4. Run
```bash
# Start Ollama in background (if not already running)
ollama serve &

# Launch the dashboard
streamlit run ui/app.py
```
Open http://localhost:8501

---

## How It Works

```
Paste JD → Job Analyzer (Mistral) → Resume Selector (deterministic) 
→ Resume Generator (Llama 3.1) → TF-IDF Scorer → Decision Logic
→ [if APPLY] Cover Letter Generator (Llama 3.1) → Dashboard
```

### Decision Thresholds (edit in config.py)
| Score | Decision |
|-------|----------|
| ≥ 72% | APPLY |
| 50–72% | MAYBE — review manually |
| < 50% | SKIP |

---

## File Structure
```
job-scraper/
├── agents/
│   ├── job_analyzer.py      # Extracts skills/requirements from JD
│   ├── resume_selector.py   # Picks sections from master resume (no LLM)
│   ├── resume_generator.py  # Tailors resume with Llama 3.1
│   └── decision_agent.py    # APPLY/SKIP/MAYBE + cover letter
├── scoring/
│   └── matcher.py           # TF-IDF cosine + skill overlap scoring
├── pipeline/
│   └── graph.py             # LangGraph state machine
├── resume/
│   └── master_resume.yaml   # YOUR master resume — edit this
├── db/
│   └── models.py            # SQLite (zero-config storage)
├── ui/
│   └── app.py               # Streamlit dashboard
├── config.py                # All thresholds & model settings
└── requirements.txt
```

---

## Adding New Job Sites
1. Create `scraper/yoursite.py` implementing the `BaseScraper` interface
2. Add the site name to `config.scraper.sites`

## Switching Models
Edit `config.py`:
```python
analyzer_model = "mistral"       # fast
resume_model   = "llama3.1"      # quality
# Alternatives: "phi3", "gemma2", "qwen2.5"
```
All models run locally via Ollama — no API keys ever.

## Why No Auto-Apply?
Auto-applying gets accounts banned on LinkedIn and Indeed.
The pipeline prepares everything — you click apply manually.
This is intentional and the right call.
