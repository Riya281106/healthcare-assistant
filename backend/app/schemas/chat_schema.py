from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any


class ChatRequest(BaseModel):
    # user identity is taken from the JWT, never from the request body
    message: str = Field(..., min_length=1, max_length=4000)


class RagSource(BaseModel):
    title: str
    category: str
    section: str
    relevance_score: Optional[float] = None


class ChatResponse(BaseModel):
    response: str
    intent: str = "GENERAL"
    urgency_tier: str = "normal"
    agent: str = "GENERAL_LLM"
    next_action: str = "GENERAL_LLM"
    rag_used: bool = False
    sources: List[RagSource] = []


class HistoryResponse(BaseModel):
    history: List[Dict[str, Any]]