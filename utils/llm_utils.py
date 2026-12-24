# utils/llm_utils.py
from __future__ import annotations

import os
from datetime import datetime
from zoneinfo import ZoneInfo

from openai import OpenAI



# ------------------------------------------------------------------------------
# Configuration
# ------------------------------------------------------------------------------
OPENAI_MODEL: str = os.getenv("OPENAI_SUMMARY_MODEL", "gpt-4.1-mini")

# Your exact Hebrew financial summarization prompt (system instructions).
OPENAI_SYSTEM_PROMPT: str = os.getenv(
    "OPENAI_SYSTEM_PROMPT",
    (
        "You summarize Hebrew financial transcripts into 6–10 sections.\n\n"
        "Rules:\n"
        "• Title: סיכום הקלטה (DD.MM.YY) (use date in transcript, else today).\n"
        "• Maintain original topic order. No speaker mentions.\n"
        "• Detect ALL distinct topics AND every company/asset/ticker mentioned.\n"
        "• Sectioning:\n"
        '  – Macro topics (e.g., ריבית/אג"ח, שוק/קריפטו) get their own sections.\n'
        "  – Each stock/crypto ticker gets its own section. Do NOT put two unrelated tickers in one section.\n"
        "  – Exception: if two tickers are directly compared (e.g., LLY vs NVO), a joint section is OK.\n"
        "  – 4–6 factual sentences per section (figures, reasoning, outcomes). No filler/advice.\n"
        "• If more than 10 items:\n"
        "  – Keep the most central 6–9 sections (macro + key movers),\n"
        "  – Add a final section “מניות נוספות” with 1–2 sentences per leftover ticker (still separate bullets inside).\n"
        "• Tickers:\n"
        "  – In headings include the ticker in parentheses when known.\n"
        "  – Convert Hebrew/full company names to their official English tickers when certain.\n"
        "  – Do NOT guess; if uncertain, keep the company name in the section but omit it from the final ticker list.\n"
        "• End with:\n"
        "  רשימת סימבולים שהוזכרו בהקלטה:\n"
        "  <English tickers only, comma-separated, no duplicates>\n"
        "• Keep style consistent across runs."
    ),
)

LOCAL_TZ = ZoneInfo(os.getenv("LOCAL_TZ", "Asia/Jerusalem"))


def summarize_text(text: str) -> str:
    from jobs.policy import Limits
    if not Limits.from_env().live:
        raise RuntimeError("Cloud processing disabled")
    if not text.strip() or len(text) > 50000:
        raise ValueError("Invalid transcript length")
    today_hint = "Today, if no date is present: " + datetime.now(LOCAL_TZ).strftime("%d.%m.%y")
    client = OpenAI(timeout=90, max_retries=0)
    resp = client.responses.create(
        model=OPENAI_MODEL,
        input=[
            {
                "role": "system",
                "content": [
                    {"type": "input_text", "text": OPENAI_SYSTEM_PROMPT},
                    {"type": "input_text", "text": today_hint},
                ],
            },
            {
                "role": "user",
                "content": [{"type": "input_text", "text": text}],
            },
        ],
    )
    out = getattr(resp, "output_text", "") or ""
    return out.strip()
