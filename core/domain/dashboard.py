"""Dashboard aggregate response model."""

from typing import List, Dict, Any

from pydantic import BaseModel, Field

from core.domain.call import CallMetrics, CallRecord


class DashboardData(BaseModel):
    """Complete dashboard data response."""

    metrics: CallMetrics
    recent_calls: List[CallRecord] = Field(default_factory=list)
    outcome_distribution: Dict[str, int] = Field(default_factory=dict)
    sentiment_distribution: Dict[str, int] = Field(default_factory=dict)
    daily_call_volume: List[Dict[str, Any]] = Field(default_factory=list)
