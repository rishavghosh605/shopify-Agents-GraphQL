from datetime import datetime, timedelta
from typing import Optional
from threading import Lock
from dataclasses import dataclass, field
from collections import defaultdict


@dataclass
class RequestMetric:
    store_id: str
    question: str
    intent: str
    confidence: str
    response_time_ms: float
    success: bool
    timestamp: datetime = field(default_factory=datetime.now)
    cache_hit: bool = False
    retry_count: int = 0
    error: Optional[str] = None


class MetricsService:
    """Collects and aggregates metrics for the analytics dashboard."""

    def __init__(self, retention_hours: int = 24):
        self._metrics: list[RequestMetric] = []
        self._lock = Lock()
        self.retention = timedelta(hours=retention_hours)

    def _cleanup_old(self):
        """Remove metrics older than retention period."""
        cutoff = datetime.now() - self.retention
        self._metrics = [m for m in self._metrics if m.timestamp > cutoff]

    def record(
        self,
        store_id: str,
        question: str,
        intent: str,
        confidence: str,
        response_time_ms: float,
        success: bool,
        cache_hit: bool = False,
        retry_count: int = 0,
        error: Optional[str] = None
    ):
        """Record a new request metric."""
        metric = RequestMetric(
            store_id=store_id,
            question=question,
            intent=intent,
            confidence=confidence,
            response_time_ms=response_time_ms,
            success=success,
            cache_hit=cache_hit,
            retry_count=retry_count,
            error=error
        )

        with self._lock:
            self._cleanup_old()
            self._metrics.append(metric)

    def get_dashboard_data(self) -> dict:
        """Get aggregated metrics for the dashboard."""
        with self._lock:
            self._cleanup_old()
            metrics = self._metrics.copy()

        if not metrics:
            return {
                "total_requests": 0,
                "success_rate": 0,
                "avg_response_time_ms": 0,
                "cache_hit_rate": 0,
                "requests_by_intent": {},
                "requests_by_confidence": {},
                "requests_by_hour": [],
                "top_stores": [],
                "error_rate": 0,
                "retry_rate": 0
            }

        total = len(metrics)
        successful = sum(1 for m in metrics if m.success)
        cache_hits = sum(1 for m in metrics if m.cache_hit)
        retried = sum(1 for m in metrics if m.retry_count > 0)
        avg_response = sum(m.response_time_ms for m in metrics) / total

        # Group by intent
        by_intent = defaultdict(int)
        for m in metrics:
            by_intent[m.intent] += 1

        # Group by confidence
        by_confidence = defaultdict(int)
        for m in metrics:
            by_confidence[m.confidence] += 1

        # Group by hour (last 24 hours)
        now = datetime.now()
        hours_data = []
        for i in range(24):
            hour_start = now - timedelta(hours=i+1)
            hour_end = now - timedelta(hours=i)
            count = sum(1 for m in metrics if hour_start <= m.timestamp < hour_end)
            hours_data.append({
                "hour": hour_start.strftime("%H:00"),
                "count": count
            })
        hours_data.reverse()

        # Top stores by request count
        store_counts = defaultdict(int)
        for m in metrics:
            store_counts[m.store_id] += 1
        top_stores = sorted(store_counts.items(), key=lambda x: x[1], reverse=True)[:10]

        # Recent errors
        recent_errors = [
            {"error": m.error, "timestamp": m.timestamp.isoformat(), "store_id": m.store_id}
            for m in metrics if m.error
        ][-10:]

        return {
            "total_requests": total,
            "success_rate": round((successful / total) * 100, 2),
            "avg_response_time_ms": round(avg_response, 2),
            "cache_hit_rate": round((cache_hits / total) * 100, 2),
            "requests_by_intent": dict(by_intent),
            "requests_by_confidence": dict(by_confidence),
            "requests_by_hour": hours_data,
            "top_stores": [{"store_id": s, "count": c} for s, c in top_stores],
            "error_rate": round(((total - successful) / total) * 100, 2),
            "retry_rate": round((retried / total) * 100, 2),
            "recent_errors": recent_errors
        }

    def get_store_metrics(self, store_id: str) -> dict:
        """Get metrics for a specific store."""
        with self._lock:
            self._cleanup_old()
            store_metrics = [m for m in self._metrics if m.store_id == store_id]

        if not store_metrics:
            return {"store_id": store_id, "total_requests": 0}

        total = len(store_metrics)
        successful = sum(1 for m in store_metrics if m.success)

        return {
            "store_id": store_id,
            "total_requests": total,
            "success_rate": round((successful / total) * 100, 2),
            "avg_response_time_ms": round(
                sum(m.response_time_ms for m in store_metrics) / total, 2
            ),
            "most_common_intent": max(
                set(m.intent for m in store_metrics),
                key=lambda i: sum(1 for m in store_metrics if m.intent == i)
            ),
            "recent_questions": [
                {"question": m.question[:100], "timestamp": m.timestamp.isoformat()}
                for m in sorted(store_metrics, key=lambda x: x.timestamp, reverse=True)[:5]
            ]
        }


# Global instance
_metrics_instance: Optional[MetricsService] = None


def get_metrics_service() -> MetricsService:
    """Get or create the global metrics service instance."""
    global _metrics_instance
    if _metrics_instance is None:
        _metrics_instance = MetricsService()
    return _metrics_instance
