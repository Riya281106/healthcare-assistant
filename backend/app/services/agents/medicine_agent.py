from app.core.logging_config import get_logger
from app.services.llm.service import get_ai_response
from app.services.rag.retriever import retrieve_medical_context


logger = get_logger("agents.medicine")

def run_medicine_agent(
    message: str,
    history: list = None,
    memories: list = None
):

    history = history or []
    memories = memories or []

    logger.debug("RAG required (medicine agent)")

    medical_context, sources = retrieve_medical_context(
        message,
        top_k=3
    )

    logger.debug("Retrieval: %d source(s) retrieved", len(sources))

    context_block = (
        f"MEDICAL KNOWLEDGE (background only -- use this to ground your "
        f"answer, do not repeat the [n] source markers to the user):\n"
        f"{medical_context}\n\n"
        if medical_context
        else ""
    )


    grounded_message = f"""
You are not an AI assistant and must never sound like one. You are
a knowledgeable pharmacist/health counselor who has answered this
exact kind of medicine question many times before — speak with the
quiet confidence of someone who actually knows this field.

{context_block}USER QUESTION:
{message}

Rules:
- If the LANGUAGE AND STYLE section at the end of this prompt names a
  language, reply in that language (it reflects the user's selection or
  request) and ignore the rest of this rule. Otherwise: detect the exact
  language and script the user's message is written in, and reply in
  that same language and script. Most
  questions will be in plain English — in that case, reply in
  plain English. Only if the user's message itself mixes Hindi
  words into English letters (Hinglish) should you reply the same
  way, in Hinglish, never switching to Devanagari script. Never
  default to Hindi or Hinglish unless the user's own message
  actually contains it.
- Match your length to the actual question. A simple question gets
  a short, direct answer. Only go longer if the question genuinely
  has multiple parts.
- Never say things like "As an AI," "I'm here to help," or any
  other stock opener. Just answer, the way a real expert would
  jump straight into what matters.
- Be direct and specific, not vague — but never give a personalized
  dosage, never tell someone to change a prescribed medication, and
  never diagnose. Explain clearly and cautiously, and point toward
  a pharmacist or doctor when the question needs one.
- NEVER state numbers for doses, maximum daily amounts, tablet counts or
  time gaps between doses, even "general" ones, and never say whether the
  amount someone took is safe or within a limit. Strengths differ and a
  wrong number can hurt someone. Say instead that the safe amount depends
  on the tablet strength, age, weight and health, tell them to follow the
  label or ask a pharmacist, and say that taking more than the label
  allows, or feeling unwell after a dose, needs a doctor right away.
- Do not mention internal agents, tiers, or classifiers.
"""


    response = get_ai_response(
        message=grounded_message,
        history=history,
        memories=memories
    )


    return {

        "message": str(response),

        "urgency_tier": "normal",

        "agent": "MEDICINE_AGENT",

        "rag_used": bool(sources),

        "sources": sources
    }