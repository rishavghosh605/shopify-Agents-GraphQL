from app.models.schemas import (
    QuestionRequest,
    AnalyticsResponse,
    IntentType,
    ConfidenceLevel,
    AgentStep,
    AgentTrace
)
from app.services.llm_service import LLMService
from app.services.shopify_service import ShopifyService, RetryableError
from app.services.cache_service import get_cache
from app.services.conversation_service import get_conversation_service
from app.services.query_validator import get_query_validator
from app.services.retry_service import RetryService, RetryConfig
from app.services.metrics_service import get_metrics_service
from typing import Optional, Any, List
import time
import httpx


class AnalyticsAgent:
    """
    Agentic workflow for processing analytics questions.

    Steps:
    1. Understand intent - Classify the user's question
    2. Plan - Determine what data is needed
    3. Generate query - Create appropriate GraphQL query
    4. Validate query - Check query safety and correctness
    5. Execute - Fetch data from Shopify (with caching and retry)
    6. Analyze - Process results with LLM
    7. Respond - Return human-friendly answer
    """

    def __init__(self, store_id: str, access_token: str, session_id: Optional[str] = None):
        self.store_id = store_id
        self.session_id = session_id
        self.llm_service = LLMService()
        self.shopify_service = ShopifyService(store_id, access_token)
        self.cache = get_cache()
        self.conversation = get_conversation_service()
        self.validator = get_query_validator()
        # Configure retry service: 3 retries, only for RetryableError
        self.retry_service = RetryService(RetryConfig(
            max_retries=3,
            base_delay_seconds=1.0,
            retryable_exceptions=(RetryableError,)
        ))
        self.metrics = get_metrics_service()
        self.steps: list[AgentStep] = []

    def _log_step(self, step: str, description: str, result: Optional[Any] = None):
        self.steps.append(AgentStep(step=step, description=description, result=result))

    async def process_question(self, question: str) -> AnalyticsResponse:
        """Main entry point for processing a user question."""
        start_time = time.time()
        cache_hit = False
        retry_count = 0
        error_msg = None

        try:
            # Step 1: Understand Intent
            self._log_step(
                "intent_classification",
                "Analyzing question to determine intent",
                None
            )
            intent = self.llm_service.classify_intent(question)
            self._log_step(
                "intent_classified",
                f"Identified intent as: {intent.value}",
                intent.value
            )

            # Step 2: Generate Query (dynamic with template fallback)
            self._log_step(
                "query_generation",
                "Generating dynamic GraphQL query for Shopify API",
                None
            )

            query = self.llm_service.generate_graphql_query(question, intent, use_dynamic=True)
            used_template_fallback = False

            self._log_step(
                "query_generated",
                "GraphQL query created (dynamic)",
                query[:200] + "..." if len(query) > 200 else query
            )

            # Step 3: Validate Query
            self._log_step(
                "query_validation",
                "Validating query for safety and correctness",
                None
            )
            validation = self.validator.validate(query)

            # If dynamic query fails validation, try template fallback
            if not validation.valid:
                self._log_step(
                    "dynamic_query_invalid",
                    f"Dynamic query validation failed: {validation.errors}, trying template fallback",
                    validation.errors
                )

                # Try template fallback
                query = self.llm_service.generate_graphql_query(question, intent, use_dynamic=False)
                used_template_fallback = True

                self._log_step(
                    "template_fallback",
                    "Using template query as fallback",
                    query[:200] + "..." if len(query) > 200 else query
                )

                # Validate template query
                validation = self.validator.validate(query)

                if not validation.valid:
                    self._log_step(
                        "query_invalid",
                        f"Template query also failed validation: {validation.errors}",
                        validation.errors
                    )
                    error_msg = f"Query validation failed: {', '.join(validation.errors)}"
                    return AnalyticsResponse(
                        answer="I generated an invalid query. Please try rephrasing your question.",
                        confidence=ConfidenceLevel.LOW,
                        intent=intent,
                        query_used=query,
                        raw_data=None
                    )

            if validation.sanitized_query:
                query = validation.sanitized_query
                self._log_step(
                    "query_sanitized",
                    f"Query was sanitized: {validation.warnings}",
                    validation.warnings
                )

            # Step 4: Check Cache
            cached_data = self.cache.get(self.store_id, query)
            if cached_data is not None:
                cache_hit = True
                self._log_step(
                    "cache_hit",
                    "Retrieved data from cache",
                    "Using cached data"
                )
                data = cached_data
            else:
                # Step 5: Execute Query with Retry
                self._log_step(
                    "query_execution",
                    "Fetching data from Shopify",
                    None
                )

                retry_result = await self.retry_service.execute_with_retry(
                    self.shopify_service.execute_graphql,
                    query,
                    fallback_result=None
                )
                retry_count = retry_result.attempts - 1

                if retry_count > 0:
                    self._log_step(
                        "retry_occurred",
                        f"Query succeeded after {retry_count} retries",
                        retry_result.errors
                    )

                if not retry_result.success or retry_result.result is None:
                    error_msg = "Failed to fetch data after retries"
                    self._log_step(
                        "query_failed",
                        f"Query failed after {retry_result.attempts} attempts",
                        retry_result.errors
                    )
                    return AnalyticsResponse(
                        answer="I encountered an error fetching data from your store after multiple attempts. Please try again later.",
                        confidence=ConfidenceLevel.LOW,
                        intent=intent,
                        query_used=query,
                        raw_data=None
                    )

                result = retry_result.result

                if not result.success:
                    # If dynamic query failed and we haven't tried template yet, try template fallback
                    if not used_template_fallback:
                        self._log_step(
                            "dynamic_execution_failed",
                            f"Dynamic query execution failed: {result.error}, trying template fallback",
                            result.error
                        )

                        # Try template fallback
                        query = self.llm_service.generate_graphql_query(question, intent, use_dynamic=False)
                        used_template_fallback = True

                        self._log_step(
                            "template_fallback",
                            "Using template query as fallback after execution failure",
                            query[:200] + "..." if len(query) > 200 else query
                        )

                        # Validate and execute template query
                        validation = self.validator.validate(query)
                        if validation.valid:
                            if validation.sanitized_query:
                                query = validation.sanitized_query

                            retry_result = await self.retry_service.execute_with_retry(
                                self.shopify_service.execute_graphql,
                                query,
                                fallback_result=None
                            )

                            if retry_result.success and retry_result.result and retry_result.result.success:
                                result = retry_result.result
                                self._log_step(
                                    "template_success",
                                    "Template query succeeded",
                                    None
                                )
                            else:
                                # Template also failed
                                error_msg = result.error
                                self._log_step(
                                    "query_failed",
                                    f"Both dynamic and template queries failed",
                                    result.error
                                )
                                return AnalyticsResponse(
                                    answer="I'm having trouble fetching data from your store right now. Please try again in a moment. If the problem persists, try disconnecting and reconnecting your store.",
                                    confidence=ConfidenceLevel.LOW,
                                    intent=intent,
                                    query_used=query,
                                    raw_data=None
                                )
                        else:
                            # Template validation failed too
                            error_msg = result.error
                            return AnalyticsResponse(
                                answer="I'm having trouble fetching data from your store right now. Please try again in a moment.",
                                confidence=ConfidenceLevel.LOW,
                                intent=intent,
                                query_used=query,
                                raw_data=None
                            )
                    else:
                        # Already tried template, nothing more to try
                        error_msg = result.error
                        self._log_step(
                            "query_failed",
                            f"Query failed: {result.error}",
                            result.error
                        )
                        return AnalyticsResponse(
                            answer="I'm having trouble fetching data from your store right now. Please try again in a moment. If the problem persists, try disconnecting and reconnecting your store.",
                            confidence=ConfidenceLevel.LOW,
                            intent=intent,
                            query_used=query,
                            raw_data=None
                        )

                data = result.data

                # Cache the successful result
                self.cache.set(self.store_id, query, data, ttl_seconds=300)
                self._log_step(
                    "cache_stored",
                    "Stored result in cache",
                    None
                )

            self._log_step(
                "query_success",
                "Successfully retrieved data from Shopify",
                "Data retrieved"
            )

            # Step 6: Analyze and Respond (with conversation context)
            self._log_step(
                "analysis",
                "Analyzing data and generating response",
                None
            )

            # Always get conversation context (last 5 messages = ~2-3 exchanges)
            conversation_context = self.conversation.get_context_for_llm(
                self.store_id, self.session_id, max_messages=5
            )

            if conversation_context:
                self._log_step(
                    "context_used",
                    f"Using {len(conversation_context)} messages from conversation history",
                    None
                )

            answer, confidence = self.llm_service.analyze_and_respond(
                question, intent, data, conversation_context if conversation_context else None
            )

            # Store in conversation history
            self.conversation.add_exchange(
                store_id=self.store_id,
                question=question,
                answer=answer,
                intent=intent.value,
                confidence=confidence.value,
                session_id=self.session_id
            )

            self._log_step(
                "response_generated",
                f"Generated response with {confidence.value} confidence",
                None
            )

            query_source = "template" if used_template_fallback else "dynamic"
            response = AnalyticsResponse(
                answer=answer,
                confidence=confidence,
                intent=intent,
                query_used=query,
                query_source=query_source,
                raw_data=data
            )

            # Record metrics
            response_time = (time.time() - start_time) * 1000
            self.metrics.record(
                store_id=self.store_id,
                question=question[:200],
                intent=intent.value,
                confidence=confidence.value,
                response_time_ms=response_time,
                success=True,
                cache_hit=cache_hit,
                retry_count=retry_count
            )

            return response

        except Exception as e:
            response_time = (time.time() - start_time) * 1000
            self.metrics.record(
                store_id=self.store_id,
                question=question[:200],
                intent="unknown",
                confidence="low",
                response_time_ms=response_time,
                success=False,
                cache_hit=cache_hit,
                retry_count=retry_count,
                error=str(e)
            )
            raise

    def get_trace(self) -> list[AgentStep]:
        """Return the execution trace for debugging/logging."""
        return self.steps
