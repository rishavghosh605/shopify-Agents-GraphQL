from pydantic import BaseModel
from typing import Optional, List, Any
from enum import Enum


class IntentType(str, Enum):
    INVENTORY = "inventory"
    SALES = "sales"
    CUSTOMERS = "customers"
    PRODUCTS = "products"
    ORDERS = "orders"


class ConfidenceLevel(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class QuestionRequest(BaseModel):
    store_id: str
    question: str
    access_token: str


class ShopifyQueryResult(BaseModel):
    query: str
    data: Any
    success: bool
    error: Optional[str] = None


class AnalyticsResponse(BaseModel):
    answer: str
    confidence: ConfidenceLevel
    intent: IntentType
    query_used: Optional[str] = None
    query_source: Optional[str] = None  # "dynamic" or "template"
    raw_data: Optional[Any] = None


class AgentStep(BaseModel):
    step: str
    description: str
    result: Optional[Any] = None


class AgentTrace(BaseModel):
    steps: List[AgentStep]
    final_response: AnalyticsResponse
