from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from typing import Optional, Any

from app.models.schemas import QuestionRequest, AnalyticsResponse, ConfidenceLevel, IntentType
from app.agents.analytics_agent import AnalyticsAgent
from app.config import get_settings
from app.services.cache_service import get_cache
from app.services.conversation_service import get_conversation_service
from app.services.metrics_service import get_metrics_service
from app.services.retry_service import get_retry_service

app = FastAPI(
    title="Shopify Analytics AI Service",
    description="AI-powered analytics service for Shopify stores",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class HealthResponse(BaseModel):
    status: str
    service: str


class AnalyzeRequest(BaseModel):
    store_id: str
    question: str
    access_token: str
    session_id: Optional[str] = None


class AnalyzeResponse(BaseModel):
    answer: str
    confidence: str
    intent: str
    query_used: Optional[str] = None
    query_source: Optional[str] = None  # "dynamic" or "template"
    session_id: Optional[str] = None


@app.get("/health", response_model=HealthResponse)
async def health_check():
    """Health check endpoint."""
    return HealthResponse(status="healthy", service="ai-service")


class DebugRequest(BaseModel):
    store_id: str
    access_token: str
    query_type: str = "customers"  # customers, orders, products


@app.post("/debug/test-query")
async def debug_test_query(request: DebugRequest):
    """
    Debug endpoint to test Shopify GraphQL queries directly.
    """
    from app.services.shopify_service import ShopifyService

    queries = {
        "customers": """{
            customers(first: 10) {
                edges {
                    node {
                        id
                        displayName
                        email
                        numberOfOrders
                    }
                }
            }
        }""",
        "orders": """{
            orders(first: 10, sortKey: CREATED_AT, reverse: true) {
                edges {
                    node {
                        id
                        name
                        createdAt
                        totalPriceSet {
                            shopMoney {
                                amount
                                currencyCode
                            }
                        }
                    }
                }
            }
        }""",
        "products": """{
            products(first: 10) {
                edges {
                    node {
                        id
                        title
                        status
                        totalInventory
                    }
                }
            }
        }"""
    }

    query = queries.get(request.query_type, queries["customers"])
    service = ShopifyService(request.store_id, request.access_token)
    result = await service.execute_graphql(query)

    return {
        "success": result.success,
        "error": result.error,
        "data": result.data,
        "query_used": query,
        "api_version": service.api_version,
        "api_url": service.base_url
    }


@app.post("/analyze", response_model=AnalyzeResponse)
async def analyze_question(request: AnalyzeRequest):
    """
    Analyze a natural language question about a Shopify store.

    This endpoint:
    1. Classifies the question intent
    2. Generates appropriate Shopify GraphQL query
    3. Validates the query for safety
    4. Fetches data from Shopify (with caching and retry)
    5. Uses LLM to generate a human-friendly response
    6. Maintains conversation context for follow-up questions
    """
    settings = get_settings()

    if not settings.openai_api_key or settings.openai_api_key == "your_openai_api_key_here":
        raise HTTPException(
            status_code=500,
            detail="OpenAI API key not configured. Please set OPENAI_API_KEY environment variable."
        )

    try:
        # Generate session_id if not provided
        session_id = request.session_id or f"{request.store_id}-default"

        agent = AnalyticsAgent(
            store_id=request.store_id,
            access_token=request.access_token,
            session_id=session_id
        )

        response = await agent.process_question(request.question)

        return AnalyzeResponse(
            answer=response.answer,
            confidence=response.confidence.value,
            intent=response.intent.value,
            query_used=response.query_used,
            query_source=response.query_source,
            session_id=session_id
        )

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error processing question: {str(e)}"
        )


@app.get("/dashboard", response_class=HTMLResponse)
async def get_dashboard():
    """
    Get metrics dashboard as a styled HTML page.
    """
    metrics = get_metrics_service()
    cache = get_cache()
    conversation = get_conversation_service()
    retry = get_retry_service()

    data = metrics.get_dashboard_data()
    cache_stats = cache.get_stats()
    conv_stats = conversation.get_stats()
    retry_stats = retry.get_stats()

    # Build intent bars
    intent_bars = ""
    max_intent = max(data.get("requests_by_intent", {}).values()) if data.get("requests_by_intent") else 1
    for intent, count in data.get("requests_by_intent", {}).items():
        width = (count / max(max_intent, 1)) * 100
        intent_bars += f'''
        <div class="bar-row">
            <span class="bar-label">{intent}</span>
            <div class="bar-container">
                <div class="bar intent-bar" style="width: {width}%"></div>
            </div>
            <span class="bar-value">{count}</span>
        </div>'''

    # Build confidence bars
    confidence_bars = ""
    for conf, count in data.get("requests_by_confidence", {}).items():
        conf_class = f"confidence-{conf}"
        confidence_bars += f'''
        <div class="badge {conf_class}" style="margin: 0.25rem;">{conf}: {count}</div>'''

    # Build hourly chart
    hourly_chart = ""
    max_hourly = max([h["count"] for h in data.get("requests_by_hour", [])]) if data.get("requests_by_hour") else 1
    for hour_data in data.get("requests_by_hour", []):
        height = (hour_data["count"] / max(max_hourly, 1)) * 100
        hourly_chart += f'''
        <div class="chart-bar" style="height: {max(height, 5)}%" title="{hour_data['hour']}: {hour_data['count']} requests"></div>'''

    # Build top stores table
    top_stores_rows = ""
    for i, store in enumerate(data.get("top_stores", [])[:5], 1):
        top_stores_rows += f'''
        <tr>
            <td>{i}</td>
            <td>{store["store_id"][:30]}...</td>
            <td>{store["count"]}</td>
        </tr>'''

    # Build recent errors list
    recent_errors = ""
    for error in data.get("recent_errors", [])[-5:]:
        recent_errors += f'''
        <div class="error-item">
            <span class="error-time">{error["timestamp"][:19]}</span>
            <span class="error-msg">{error["error"][:100]}...</span>
        </div>'''

    html = f'''
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Analytics Dashboard - Shopify AI</title>
    <style>
        * {{ margin: 0; padding: 0; box-sizing: border-box; }}
        body {{
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            min-height: 100vh;
            color: #333;
            padding: 2rem;
        }}
        .container {{ max-width: 1200px; margin: 0 auto; }}
        header {{
            text-align: center;
            color: white;
            margin-bottom: 2rem;
        }}
        header h1 {{ font-size: 2.5rem; margin-bottom: 0.5rem; }}
        .subtitle {{ opacity: 0.9; font-size: 1.1rem; }}
        .grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
            gap: 1.5rem;
            margin-bottom: 1.5rem;
        }}
        .card {{
            background: white;
            border-radius: 12px;
            padding: 1.5rem;
            box-shadow: 0 4px 6px rgba(0,0,0,0.1);
        }}
        .card h2 {{
            font-size: 1rem;
            color: #666;
            margin-bottom: 0.5rem;
            text-transform: uppercase;
            letter-spacing: 0.5px;
        }}
        .card .value {{
            font-size: 2.5rem;
            font-weight: 700;
            color: #333;
        }}
        .card .unit {{
            font-size: 1rem;
            color: #888;
            margin-left: 0.25rem;
        }}
        .card.success .value {{ color: #2e7d32; }}
        .card.warning .value {{ color: #ef6c00; }}
        .card.error .value {{ color: #c62828; }}
        .card.info .value {{ color: #1565c0; }}
        .wide {{ grid-column: span 2; }}
        .chart-container {{
            display: flex;
            align-items: flex-end;
            height: 120px;
            gap: 4px;
            padding-top: 1rem;
        }}
        .chart-bar {{
            flex: 1;
            background: linear-gradient(to top, #667eea, #764ba2);
            border-radius: 4px 4px 0 0;
            min-height: 5px;
            transition: height 0.3s;
        }}
        .chart-bar:hover {{
            opacity: 0.8;
        }}
        .bar-row {{
            display: flex;
            align-items: center;
            margin-bottom: 0.5rem;
        }}
        .bar-label {{
            width: 80px;
            font-size: 0.85rem;
            text-transform: capitalize;
        }}
        .bar-container {{
            flex: 1;
            height: 20px;
            background: #f0f0f0;
            border-radius: 10px;
            overflow: hidden;
            margin: 0 0.5rem;
        }}
        .bar {{
            height: 100%;
            border-radius: 10px;
        }}
        .intent-bar {{
            background: linear-gradient(90deg, #667eea, #764ba2);
        }}
        .bar-value {{
            width: 30px;
            text-align: right;
            font-weight: 600;
        }}
        .badge {{
            display: inline-block;
            padding: 0.25rem 0.75rem;
            border-radius: 20px;
            font-size: 0.75rem;
            font-weight: 600;
        }}
        .confidence-high {{ background: #c8e6c9; color: #2e7d32; }}
        .confidence-medium {{ background: #fff3e0; color: #ef6c00; }}
        .confidence-low {{ background: #ffebee; color: #c62828; }}
        table {{
            width: 100%;
            border-collapse: collapse;
            margin-top: 1rem;
        }}
        th, td {{
            text-align: left;
            padding: 0.5rem;
            border-bottom: 1px solid #eee;
        }}
        th {{ color: #666; font-weight: 600; font-size: 0.85rem; }}
        .error-item {{
            padding: 0.5rem;
            background: #fff5f5;
            border-radius: 6px;
            margin-bottom: 0.5rem;
            font-size: 0.85rem;
        }}
        .error-time {{ color: #888; margin-right: 0.5rem; }}
        .error-msg {{ color: #c62828; }}
        .refresh-btn {{
            background: white;
            border: none;
            padding: 0.5rem 1rem;
            border-radius: 6px;
            cursor: pointer;
            font-weight: 600;
            margin-top: 1rem;
        }}
        .refresh-btn:hover {{ background: #f0f0f0; }}
        .stat-row {{
            display: flex;
            justify-content: space-between;
            padding: 0.5rem 0;
            border-bottom: 1px solid #eee;
        }}
        .stat-row:last-child {{ border-bottom: none; }}
        .stat-label {{ color: #666; }}
        .stat-value {{ font-weight: 600; }}
    </style>
</head>
<body>
    <div class="container">
        <header>
            <h1>Analytics Dashboard</h1>
            <p class="subtitle">Real-time metrics for Shopify AI Service</p>
        </header>

        <div class="grid">
            <div class="card">
                <h2>Total Requests</h2>
                <div class="value">{data.get("total_requests", 0)}</div>
            </div>
            <div class="card success">
                <h2>Success Rate</h2>
                <div class="value">{data.get("success_rate", 0)}<span class="unit">%</span></div>
            </div>
            <div class="card info">
                <h2>Avg Response Time</h2>
                <div class="value">{data.get("avg_response_time_ms", 0):.0f}<span class="unit">ms</span></div>
            </div>
            <div class="card">
                <h2>Cache Hit Rate</h2>
                <div class="value">{data.get("cache_hit_rate", 0)}<span class="unit">%</span></div>
            </div>
        </div>

        <div class="grid">
            <div class="card">
                <h2>Cache Stats</h2>
                <div class="stat-row">
                    <span class="stat-label">Cached Entries</span>
                    <span class="stat-value">{cache_stats.get("total_entries", 0)}</span>
                </div>
                <div class="stat-row">
                    <span class="stat-label">Cache Hits</span>
                    <span class="stat-value">{cache_stats.get("hits", 0)}</span>
                </div>
                <div class="stat-row">
                    <span class="stat-label">Cache Misses</span>
                    <span class="stat-value">{cache_stats.get("misses", 0)}</span>
                </div>
            </div>
            <div class="card">
                <h2>Conversations</h2>
                <div class="stat-row">
                    <span class="stat-label">Active Sessions</span>
                    <span class="stat-value">{conv_stats.get("active_conversations", 0)}</span>
                </div>
                <div class="stat-row">
                    <span class="stat-label">Total Messages</span>
                    <span class="stat-value">{conv_stats.get("total_messages", 0)}</span>
                </div>
                <div class="stat-row">
                    <span class="stat-label">Unique Stores</span>
                    <span class="stat-value">{conv_stats.get("stores_with_conversations", 0)}</span>
                </div>
            </div>
            <div class="card">
                <h2>Retry Stats</h2>
                <div class="stat-row">
                    <span class="stat-label">Total Calls</span>
                    <span class="stat-value">{retry_stats.get("total_calls", 0)}</span>
                </div>
                <div class="stat-row">
                    <span class="stat-label">First Try Success</span>
                    <span class="stat-value">{retry_stats.get("successful_first_try", 0)}</span>
                </div>
                <div class="stat-row">
                    <span class="stat-label">After Retry</span>
                    <span class="stat-value">{retry_stats.get("successful_after_retry", 0)}</span>
                </div>
                <div class="stat-row">
                    <span class="stat-label">Failed</span>
                    <span class="stat-value">{retry_stats.get("failed_after_retries", 0)}</span>
                </div>
            </div>
            <div class="card {'error' if data.get('error_rate', 0) > 10 else 'success'}">
                <h2>Error Rate</h2>
                <div class="value">{data.get("error_rate", 0)}<span class="unit">%</span></div>
            </div>
        </div>

        <div class="grid">
            <div class="card wide">
                <h2>Requests by Hour (Last 24h)</h2>
                <div class="chart-container">
                    {hourly_chart if hourly_chart else '<div style="color: #888; text-align: center; width: 100%;">No data yet</div>'}
                </div>
            </div>
        </div>

        <div class="grid">
            <div class="card">
                <h2>Requests by Intent</h2>
                {intent_bars if intent_bars else '<div style="color: #888;">No data yet</div>'}
            </div>
            <div class="card">
                <h2>Confidence Distribution</h2>
                <div style="padding: 1rem 0;">
                    {confidence_bars if confidence_bars else '<div style="color: #888;">No data yet</div>'}
                </div>
            </div>
        </div>

        <div class="grid">
            <div class="card">
                <h2>Top Stores</h2>
                <table>
                    <tr><th>#</th><th>Store</th><th>Requests</th></tr>
                    {top_stores_rows if top_stores_rows else '<tr><td colspan="3" style="color: #888;">No data yet</td></tr>'}
                </table>
            </div>
            <div class="card">
                <h2>Recent Errors</h2>
                {recent_errors if recent_errors else '<div style="color: #888; padding: 1rem 0;">No errors</div>'}
            </div>
        </div>

        <div style="text-align: center; margin-top: 2rem;">
            <button class="refresh-btn" onclick="location.reload()">Refresh Dashboard</button>
            <a href="/dashboard/json" class="refresh-btn" style="text-decoration: none; margin-left: 0.5rem;">View JSON</a>
        </div>
    </div>

    <script>
        // Auto-refresh every 30 seconds
        setTimeout(() => location.reload(), 30000);
    </script>
</body>
</html>
'''
    return HTMLResponse(content=html)


@app.get("/dashboard/json")
async def get_dashboard_json():
    """Get metrics dashboard data as JSON."""
    metrics = get_metrics_service()
    cache = get_cache()
    conversation = get_conversation_service()
    retry = get_retry_service()

    return {
        "metrics": metrics.get_dashboard_data(),
        "cache": cache.get_stats(),
        "conversations": conversation.get_stats(),
        "retry": retry.get_stats()
    }


@app.get("/dashboard/store/{store_id}")
async def get_store_dashboard(store_id: str):
    """Get metrics for a specific store."""
    metrics = get_metrics_service()
    return metrics.get_store_metrics(store_id)


@app.delete("/cache")
async def clear_cache():
    """Clear all cached Shopify responses."""
    cache = get_cache()
    cleared = cache.clear()
    return {"message": f"Cleared {cleared} cache entries"}


@app.delete("/cache/{store_id}")
async def clear_store_cache(store_id: str):
    """Clear cached responses for a specific store."""
    cache = get_cache()
    cleared = cache.invalidate_store(store_id)
    return {"message": f"Cleared {cleared} cache entries for store {store_id}"}


@app.delete("/conversations/{store_id}")
async def clear_conversation(store_id: str, session_id: Optional[str] = None):
    """Clear conversation history for a store."""
    conversation = get_conversation_service()
    cleared = conversation.clear_conversation(store_id, session_id)
    return {"message": "Conversation cleared" if cleared else "No conversation found"}


@app.get("/")
async def root():
    """Root endpoint with API info."""
    return {
        "service": "Shopify Analytics AI Service",
        "version": "1.0.0",
        "features": [
            "Response caching (5 min TTL)",
            "Conversation memory for follow-ups",
            "Query validation and sanitization",
            "Retry with exponential backoff",
            "Metrics dashboard"
        ],
        "endpoints": {
            "health": "/health",
            "analyze": "/analyze (POST)",
            "dashboard": "/dashboard",
            "store_dashboard": "/dashboard/store/{store_id}",
            "clear_cache": "/cache (DELETE)",
            "clear_store_cache": "/cache/{store_id} (DELETE)",
            "clear_conversation": "/conversations/{store_id} (DELETE)"
        }
    }
