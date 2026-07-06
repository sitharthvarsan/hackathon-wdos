"""
LLM Engine — OpenRouter + Groq sequential fallback.

Provider chain (automatic, no user action needed):
  1. OpenRouter free models  (OPENROUTER_API_KEY in .env)
  2. Groq free models        (GROQ_API_KEY in .env)  ← fallback if OpenRouter exhausted

Three capabilities:
  1. explain_recommendation()  — why this candidate for this demand
  2. generate_briefing()       — board-ready executive summary from RIS snapshot
  3. parse_nl_query()          — natural language → structured demand filter dict
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
from dataclasses import dataclass
from typing import Any

log = logging.getLogger(__name__)

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
GROQ_BASE_URL       = "https://api.groq.com/openai/v1"

# ── OpenRouter free models (tried first, in order) ───────────────────────────
OPENROUTER_MODELS = [
    "openai/gpt-oss-120b:free",
    "meta-llama/llama-3.3-70b-instruct:free",
    "nousresearch/hermes-3-llama-3.1-405b:free",
    "google/gemma-4-31b-it:free",
    "google/gemma-4-26b-a4b-it:free",
    "qwen/qwen3-next-80b-a3b-instruct:free",
    "nvidia/nemotron-3-super-120b-a12b:free",
]

# ── Groq free models (tried if all OpenRouter models fail) ───────────────────
GROQ_MODELS = [
    "llama-3.3-70b-versatile",
    "llama3-70b-8192",
    "gemma2-9b-it",
    "mixtral-8x7b-32768",
]

# Kept for compatibility
FREE_MODELS = OPENROUTER_MODELS
FAST_MODEL  = OPENROUTER_MODELS[0]
SMART_MODEL = OPENROUTER_MODELS[0]


def _try_provider(base_url: str, api_key: str, model: str,
                  system: str, user: str, max_tokens: int) -> str | None:
    """Attempt one model on one provider. Returns text or None on soft errors."""
    import time
    from openai import OpenAI, APIStatusError
    client = OpenAI(base_url=base_url, api_key=api_key)
    try:
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role": "system", "content": system},
                      {"role": "user",   "content": user}],
            max_tokens=max_tokens,
            temperature=0.3,
        )
        return resp.choices[0].message.content.strip()
    except APIStatusError as e:
        if e.status_code == 429:
            wait = int((e.body or {}).get("error", {}).get("metadata", {})
                       .get("retry_after_seconds", 5)) + 1
            log.warning("LLM 429 on %s/%s — waiting %ds", base_url, model, wait)
            time.sleep(min(wait, 20))
        elif e.status_code in (400, 402, 404):
            log.warning("LLM %d on %s/%s — skipping", e.status_code, base_url, model)
        else:
            raise
        return None


def _call(system: str, user: str, model: str = FAST_MODEL, max_tokens: int = 300) -> str:
    """
    Try OpenRouter models first; if all fail, try Groq models.
    Raises RuntimeError only when every provider and model is exhausted.
    """
    or_key   = os.environ.get("OPENROUTER_API_KEY", "")
    groq_key = os.environ.get("GROQ_API_KEY", "")

    if not or_key and not groq_key:
        raise RuntimeError("No LLM API key found. Add OPENROUTER_API_KEY or GROQ_API_KEY to .env.")

    # Build trial list: requested model first, then the rest
    or_models   = ([model] + [m for m in OPENROUTER_MODELS if m != model]) if or_key else []
    groq_models = GROQ_MODELS if groq_key else []

    last_err: Exception | None = None

    # ── 1. OpenRouter ────────────────────────────────────────────────────────
    for m in or_models:
        try:
            result = _try_provider(OPENROUTER_BASE_URL, or_key, m, system, user, max_tokens)
            if result is not None:
                log.info("LLM: OpenRouter/%s responded", m)
                return result
        except Exception as e:
            last_err = e
            log.warning("LLM OpenRouter/%s raised: %s", m, e)

    log.warning("All OpenRouter models exhausted — trying Groq")

    # ── 2. Groq fallback ─────────────────────────────────────────────────────
    for m in groq_models:
        try:
            result = _try_provider(GROQ_BASE_URL, groq_key, m, system, user, max_tokens)
            if result is not None:
                log.info("LLM: Groq/%s responded", m)
                return result
        except Exception as e:
            last_err = e
            log.warning("LLM Groq/%s raised: %s", m, e)

    raise RuntimeError(f"All LLM providers failed. Last error: {last_err}")


def _cache_key(*parts: Any) -> str:
    payload = json.dumps(parts, default=str, sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()[:16]


# ── in-process response cache (avoids re-calling on Streamlit reruns) ──────

_RESPONSE_CACHE: dict[str, str] = {}


def _cached_call(cache_key: str, system: str, user: str,
                 model: str = FAST_MODEL, max_tokens: int = 300) -> str:
    if cache_key in _RESPONSE_CACHE:
        return _RESPONSE_CACHE[cache_key]
    result = _call(system, user, model=model, max_tokens=max_tokens)
    _RESPONSE_CACHE[cache_key] = result
    return result


# ── public functions ────────────────────────────────────────────────────────

@dataclass
class ExplanationResult:
    employee_id: str
    demand_id: str
    headline: str
    detail: str
    confidence_note: str


def explain_recommendation(
    employee_id: str,
    demand_id: str,
    composite_score: float,
    track: str,
    recommendation_confidence: str,
    evidence: list[dict],
    demand_context: dict,
    employee_context: dict,
) -> ExplanationResult:
    """
    Generate a plain-English explanation of why this employee is recommended.
    Uses gpt-4o-mini via OpenRouter. Response is in-process cached by input hash.
    """
    key = _cache_key("explain", employee_id, demand_id, composite_score)
    system = (
        "You are a resource manager. Use simple, plain English — no jargon. "
        "Always mention the actual score and numbers given to you. "
        "Output exactly three parts separated by '|': "
        "HEADLINE (max 12 words, say why they are a good fit) | "
        "DETAIL (max 40 words, use plain English, mention 2-3 specific numbers from the evidence) | "
        "CONFIDENCE_NOTE (max 15 words, say how sure we are and why)"
    )
    ev_text = ", ".join(f"{e['factor']} {e['value']:.2f}" for e in evidence)
    user = (
        f"Demand: {demand_context.get('required_coe','?')} role for {demand_context.get('client_id','?')}, "
        f"starting {demand_context.get('start_date','TBD')}, "
        f"FTE: {demand_context.get('fte_required', 100):.0f}%, "
        f"confidence tier: {demand_context.get('confidence_tier','?')}.\n"
        f"Candidate: {employee_id}, Track {track} ({recommendation_confidence} confidence), "
        f"composite score {composite_score:.3f}.\n"
        f"Scoring evidence: {ev_text}.\n"
        f"Employee grade: {employee_context.get('grade','?')}, "
        f"COE: {employee_context.get('coe','?')}, "
        f"remaining FTE: {employee_context.get('remaining_fte', '?')}%."
    )
    try:
        raw = _cached_call(key, system, user, model=FAST_MODEL, max_tokens=120)
        parts = [p.strip() for p in raw.split("|")]
        headline = parts[0] if len(parts) > 0 else f"Best fit: {employee_id}"
        detail = parts[1] if len(parts) > 1 else raw
        confidence_note = parts[2] if len(parts) > 2 else f"Track {track} — {recommendation_confidence}"
    except Exception as exc:
        log.warning("LLM explain failed: %s", exc)
        headline = f"{employee_id} — score {composite_score:.3f}"
        detail = f"Track {track} | {recommendation_confidence} confidence | {ev_text}"
        confidence_note = "LLM unavailable"
    return ExplanationResult(
        employee_id=employee_id,
        demand_id=demand_id,
        headline=headline,
        detail=detail,
        confidence_note=confidence_note,
    )


def generate_briefing(snapshot: dict) -> str:
    """
    Generate a board-ready executive briefing paragraph from the current WDOS snapshot.
    Uses gpt-4o via OpenRouter for higher quality output.
    """
    key = _cache_key("briefing", snapshot)
    system = (
        "You are a workforce advisor giving a simple weekly update to management. "
        "Use plain, everyday English — no corporate jargon. "
        "Structure your answer as bullet points, NOT a paragraph. "
        "Always quote the actual numbers given to you (scores, counts, percentages, £ amounts). "
        "Format:\n"
        "• Start with 1 sentence: overall health in simple words + the RIS score\n"
        "• 3-4 bullets: what is going well, what needs attention, biggest risk right now\n"
        "• 1 final bullet: the single most important action to take this week\n"
        "Keep each bullet under 20 words. Be specific, not vague."
    )
    user = json.dumps(snapshot, default=str, indent=2)
    try:
        return _cached_call(key, system, user, model=SMART_MODEL, max_tokens=250)
    except Exception as exc:
        log.warning("LLM briefing failed: %s", exc)
        ris = snapshot.get("ris_score", "?")
        bench = snapshot.get("bench_rate_pct", "?")
        return (
            f"RIS: {ris}/100 | Bench rate: {bench}% | "
            "Full LLM briefing unavailable — check OPENROUTER_API_KEY."
        )


def parse_nl_query(query: str) -> dict:
    """
    Convert a natural language workforce query into a structured filter dict.
    Returns keys: coe, skills, available_within_days, min_probability, confidence_tier.
    Any key not detected is omitted from the returned dict.
    """
    key = _cache_key("nlq", query)
    system = (
        "You are a workforce query parser. Extract search intent from natural language. "
        "Return ONLY valid JSON with these optional keys: "
        '{"coe": str, "skills": [str], "available_within_days": int, '
        '"min_probability": float, "confidence_tier": str}. '
        "Omit keys you cannot infer. confidence_tier must be one of: "
        "CONFIRMED, HIGH, PROBABILISTIC. Never add extra keys."
    )
    try:
        raw = _cached_call(key, system, query, model=FAST_MODEL, max_tokens=150)
        clean = raw.strip().lstrip("```json").rstrip("```").strip()
        return json.loads(clean)
    except Exception as exc:
        log.warning("LLM NLQ parse failed: %s", exc)
        return {}


def compare_candidates(demand_context: dict, candidate_a: dict, candidate_b: dict) -> str:
    """
    Narrate a comparison of two candidates using ONLY the deterministic evidence
    passed in. The LLM does not score or rank — both scores/evidence are already
    computed by the Decision Engine; this only explains the trade-off in business
    terms. Falls back to a deterministic summary if the LLM is unavailable.
    """
    key = _cache_key("compare", demand_context.get("demand_id"),
                     candidate_a.get("employee_id"), candidate_b.get("employee_id"),
                     candidate_a.get("composite_score"), candidate_b.get("composite_score"))
    system = (
        "You are a resource manager helping a team leader pick between two people for a role. "
        "Use simple, plain English — like you are explaining to someone in a 2-minute chat. "
        "The scores and evidence are already calculated — do not change or invent numbers, just explain them. "
        "Format your answer as bullet points:\n"
        "• Who is the better fit and the main reason why (mention their actual score)\n"
        "• What the other person is still good at\n"
        "• Any risk or thing to watch out for\n"
        "• Your recommendation in one simple sentence\n"
        "Keep each bullet under 20 words. No jargon."
    )
    user = (
        f"Role: {demand_context.get('required_coe','?')} for {demand_context.get('client_id','?')}, "
        f"{demand_context.get('fte_required',100):.0f}% FTE.\n"
        f"Candidate A {candidate_a.get('employee_id')}: composite {candidate_a.get('composite_score'):.2f}, "
        f"track {candidate_a.get('track')}, evidence {candidate_a.get('evidence')}.\n"
        f"Candidate B {candidate_b.get('employee_id')}: composite {candidate_b.get('composite_score'):.2f}, "
        f"track {candidate_b.get('track')}, evidence {candidate_b.get('evidence')}."
    )
    try:
        return _cached_call(key, system, user, model=SMART_MODEL, max_tokens=220)
    except Exception as exc:
        log.warning("LLM compare failed: %s", exc)
        a, b = candidate_a, candidate_b
        lead = a if a.get("composite_score", 0) >= b.get("composite_score", 0) else b
        other = b if lead is a else a
        return (f"{lead['employee_id']} has the higher decision-readiness score "
                f"({lead.get('composite_score',0)*100:.0f}% vs {other.get('composite_score',0)*100:.0f}%) "
                f"and is the stronger match on the deterministic evidence. "
                f"{other['employee_id']} remains a valid alternative. Manager makes the final call. "
                f"(AI narration unavailable — deterministic summary shown.)")


def narrate_portfolio(facts: dict) -> str:
    """
    Narrate portfolio-level business intelligence. Every figure is pre-computed by
    PortfolioAnalytics (deterministic); the LLM only turns the numbers into an
    executive narrative and never produces its own figures.
    """
    key = _cache_key("portfolio", facts)
    system = (
        "You are a workforce advisor giving a simple business summary to leadership. "
        "Use plain, everyday English — no jargon or corporate language. "
        "ALL numbers are pre-calculated and accurate — always quote them exactly, never change them. "
        "Format your answer as bullet points:\n"
        "• How much money is at risk right now (use the £ figures given)\n"
        "• How much capacity is sitting idle on the bench (use the £ figures given)\n"
        "• Where the biggest pressure is (which team or practice area)\n"
        "• What we should do right now — one clear action\n"
        "Keep each bullet under 25 words. Be direct and specific."
    )
    user = json.dumps(facts, default=str, indent=2)
    try:
        return _cached_call(key, system, user, model=SMART_MODEL, max_tokens=260)
    except Exception as exc:
        log.warning("LLM portfolio narration failed: %s", exc)
        return (f"£{facts.get('weekly_revenue_at_risk_gbp',0):,.0f}/week is at risk across "
                f"{facts.get('undecided_confirmed_demands',0)} unstaffed confirmed demands "
                f"(£{facts.get('annual_revenue_at_risk_gbp',0):,.0f}/yr). Opportunity cost of demand "
                f"of idle bench capacity is "
                f"£{facts.get('opportunity_cost_weekly_gbp',0):,.0f}/week; the 6-month forecast implies "
                f"~{facts.get('headcount_gap_6m',0)} net hires. "
                f"(AI narration unavailable — deterministic summary shown.)")


def answer_question(question: str, context: dict) -> str:
    """
    Answer a natural language question about the current workforce state.
    The LLM explains and summarises — it does NOT calculate or rank.
    Uses gpt-4o for best quality conversational response.
    """
    key = _cache_key("qa", question, context)
    system = (
        "You are a helpful workforce advisor. Answer in simple, everyday English — "
        "like explaining to a colleague, not writing a report. "
        "Always use bullet points. Never write a paragraph. "
        "Always quote the actual numbers from the data given to you — scores, counts, "
        "percentages, £ amounts. Never say 'based on the data' — just state the facts directly. "
        "Do not calculate or rank anything — only explain what the numbers mean. "
        "Format:\n"
        "• Direct answer to the question in one sentence (with actual numbers)\n"
        "• 2-4 bullets with supporting facts from the data\n"
        "• 1 bullet: what to do next\n"
        "Keep each bullet under 20 words. If you do not have enough data to answer, say so clearly."
    )

    ctx_text = json.dumps(context, default=str, indent=2)
    user = f"Question: {question}\n\nLive WDOS workforce data:\n{ctx_text}"
    try:
        return _cached_call(key, system, user, model=SMART_MODEL, max_tokens=350)
    except Exception as exc:
        log.warning("LLM QA failed: %s", exc)
        return f"AI error: {exc}"
