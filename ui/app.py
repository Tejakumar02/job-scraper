"""
ui/app.py — Streamlit dashboard for the Job Scraper pipeline.

Run: streamlit run ui/app.py
"""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import streamlit as st
import yaml
from pathlib import Path

from db.models import DatabaseManager

st.set_page_config(
    page_title="Job Scraper",
    page_icon="🎯",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Custom CSS ────────────────────────────────────────────────────────────────
st.markdown("""
<style>
  .score-badge { padding: 4px 12px; border-radius: 999px; font-size: 13px; font-weight: 600; }
  .apply  { background: #dcfce7; color: #166534; }
  .maybe  { background: #fef9c3; color: #854d0e; }
  .skip   { background: #fee2e2; color: #991b1b; }
  .metric-card { background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; padding: 16px; margin: 6px 0; }
  .skill-pill { display: inline-block; background: #eff6ff; color: #1d4ed8; border-radius: 999px; padding: 2px 10px; font-size: 12px; margin: 2px; }
  .missing-pill { background: #fff1f2; color: #be123c; }
</style>
""", unsafe_allow_html=True)

db = DatabaseManager()


# ── Sidebar: Run Pipeline ─────────────────────────────────────────────────────
with st.sidebar:
    st.title("🎯 Job Scraper")
    st.markdown("---")

    mode = st.radio("Mode", ["Paste Job Description", "Scrape from URL"])

    if mode == "Paste Job Description":
        job_url = st.text_input("Job URL (for tracking)", placeholder="https://linkedin.com/jobs/...")
        job_text = st.text_area(
            "Paste Job Description",
            height=300,
            placeholder="Copy and paste the full job description here..."
        )
    else:
        job_url = st.text_input("Job URL to scrape", placeholder="https://linkedin.com/jobs/view/...")
        job_text = None

    st.markdown("---")
    run_btn = st.button("🚀 Analyze & Generate", type="primary", use_container_width=True)

    if run_btn:
        if not job_url:
            st.error("Please provide a job URL")
        elif mode == "Paste Job Description" and not job_text:
            st.error("Please paste the job description")
        else:
            with st.spinner("Running pipeline..."):
                try:
                    from pipeline.graph import pipeline

                    if mode == "Scrape from URL" and not job_text:
                        # Basic scrape fallback — Playwright would replace this
                        import requests as req
                        from bs4 import BeautifulSoup
                        r = req.get(job_url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
                        soup = BeautifulSoup(r.text, "html.parser")
                        job_text = soup.get_text(separator="\n", strip=True)[:8000]

                    result = pipeline.invoke({
                        "job_url": job_url,
                        "job_raw_text": job_text,
                        "errors": [],
                    })
                    st.session_state["result"] = result
                    st.success(f"Done! Decision: {result.get('decision', '?')}")
                except Exception as e:
                    st.error(f"Pipeline error: {e}")
                    st.exception(e)


# ── Main Area ─────────────────────────────────────────────────────────────────
tab1, tab2, tab3 = st.tabs(["📋 Current Result", "📊 All Jobs", "⚙️ Settings"])

with tab1:
    if "result" not in st.session_state:
        st.info("Run the pipeline from the sidebar to see results here.")
    else:
        r = st.session_state["result"]

        # Header
        col1, col2, col3 = st.columns([3, 1, 1])
        with col1:
            st.subheader(f"{r.get('job_title', '?')} @ {r.get('company', '?')}")
            decision = r.get("decision", "?")
            css_class = decision.lower() if decision in ("APPLY", "SKIP", "MAYBE") else ""
            st.markdown(
                f'<span class="score-badge {css_class}">{decision}</span>',
                unsafe_allow_html=True
            )
        with col2:
            score = r.get("match_score", 0)
            st.metric("Match Score", f"{score:.0%}")
        with col3:
            st.metric("Seniority", r.get("seniority", "?").title())

        st.caption(r.get("decision_reason", ""))
        st.markdown("---")

        # Score breakdown
        breakdown = r.get("score_breakdown", {})
        if breakdown:
            cols = st.columns(3)
            cols[0].metric("Skill Overlap", f"{breakdown.get('skill_overlap', 0):.0%}")
            cols[1].metric("Semantic Sim.", f"{breakdown.get('semantic_similarity', 0):.0%}")
            cols[2].metric("Keyword Match", f"{breakdown.get('experience_keyword', 0):.0%}")

            matched = breakdown.get("matched_skills", [])
            missing = breakdown.get("missing_skills", [])

            if matched:
                pills = " ".join(f'<span class="skill-pill">{s}</span>' for s in matched)
                st.markdown(f"**Matched skills:** {pills}", unsafe_allow_html=True)
            if missing:
                pills = " ".join(f'<span class="skill-pill missing-pill">{s}</span>' for s in missing)
                st.markdown(f"**Missing skills:** {pills}", unsafe_allow_html=True)

        st.markdown("---")

        # Tailored Resume
        with st.expander("📄 Tailored Resume", expanded=True):
            resume_text = r.get("tailored_resume_text", "")
            if resume_text:
                st.text_area("Resume Text (copy-ready)", resume_text, height=400)
                resume_html = r.get("tailored_resume_html", "")
                if resume_html:
                    if st.button("⬇️ Download Resume PDF"):
                        try:
                            from weasyprint import HTML
                            import tempfile
                            with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as f:
                                HTML(string=resume_html).write_pdf(f.name)
                                with open(f.name, "rb") as pdf:
                                    st.download_button(
                                        "Download PDF",
                                        data=pdf.read(),
                                        file_name=f"resume_{r.get('company','')}.pdf",
                                        mime="application/pdf",
                                    )
                        except ImportError:
                            st.warning("WeasyPrint not installed. Run: pip install weasyprint")
            else:
                st.info("No resume generated yet.")

        # Cover Letter
        with st.expander("✉️ Cover Letter", expanded=decision == "APPLY"):
            cl_text = r.get("cover_letter_text", "")
            if cl_text:
                subject = r.get("cover_letter_subject", "")
                if subject:
                    st.text_input("Email Subject", subject)
                st.text_area("Cover Letter", cl_text, height=300)
            elif decision == "APPLY":
                st.warning("Cover letter generation failed. Check logs.")
            else:
                st.info("Cover letter only generated for APPLY decisions.")

        # Errors
        errors = r.get("errors", [])
        if errors:
            with st.expander("⚠️ Errors"):
                for e in errors:
                    st.error(e)


with tab2:
    st.subheader("All Processed Jobs")
    jobs = db.get_all_jobs()

    if not jobs:
        st.info("No jobs processed yet.")
    else:
        # Summary metrics
        total = len(jobs)
        apply_count = sum(1 for j in jobs if j["decision"] == "APPLY")
        maybe_count = sum(1 for j in jobs if j["decision"] == "MAYBE")
        skip_count = sum(1 for j in jobs if j["decision"] == "SKIP")

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Total Analyzed", total)
        c2.metric("Apply", apply_count, delta_color="normal")
        c3.metric("Maybe", maybe_count)
        c4.metric("Skip", skip_count)

        st.markdown("---")

        # Filter
        filter_dec = st.selectbox("Filter by decision", ["All", "APPLY", "MAYBE", "SKIP"])
        filtered = jobs if filter_dec == "All" else [j for j in jobs if j["decision"] == filter_dec]

        for job in filtered:
            with st.container():
                col1, col2, col3 = st.columns([4, 1, 1])
                with col1:
                    st.markdown(f"**{job['title']}** @ {job['company']}")
                    st.caption(job.get("reason", ""))
                with col2:
                    d = job["decision"]
                    cls = d.lower() if d in ("APPLY", "SKIP", "MAYBE") else ""
                    st.markdown(f'<span class="score-badge {cls}">{d}</span>', unsafe_allow_html=True)
                with col3:
                    score = job.get("score") or 0
                    st.metric("Score", f"{score:.0%}", label_visibility="collapsed")
                st.markdown("---")


with tab3:
    st.subheader("Configuration")

    config_path = Path("config.py")
    resume_path = Path("resume/master_resume.yaml")

    with st.expander("🎛️ Scoring Thresholds"):
        from config import config as cfg
        apply_t = st.slider("Apply Threshold", 0.5, 1.0, cfg.scoring.apply_threshold, 0.01)
        maybe_t = st.slider("Maybe Threshold", 0.3, 0.8, cfg.scoring.maybe_threshold, 0.01)
        st.caption(f"Score ≥ {apply_t:.0%} → APPLY | ≥ {maybe_t:.0%} → MAYBE | else SKIP")

    with st.expander("🤖 Model Settings"):
        st.code(f"""
Analyzer:      {cfg.model.analyzer_model}
Resume gen:    {cfg.model.resume_model}
Cover letter:  {cfg.model.cover_letter_model}
Ollama URL:    {cfg.model.ollama_base_url}
Temperature:   {cfg.model.temperature}
        """)

    with st.expander("📄 Master Resume (YAML)"):
        if resume_path.exists():
            content = resume_path.read_text()
            edited = st.text_area("Edit master_resume.yaml", content, height=500)
            if st.button("💾 Save Resume"):
                resume_path.write_text(edited)
                st.success("Saved! Reload the page to use updated resume.")
        else:
            st.error(f"Not found: {resume_path}")
