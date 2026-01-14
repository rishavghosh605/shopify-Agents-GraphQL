import httpx
import logging
from typing import Dict, Any, Optional
from app.models.schemas import ShopifyQueryResult

logger = logging.getLogger(__name__)


class RetryableError(Exception):
    """Error that should trigger a retry."""
    pass


class ShopifyService:
    def __init__(self, store_id: str, access_token: str):
        self.store_id = store_id
        self.access_token = access_token
        self.api_version = "2025-10"
        self.base_url = f"https://{store_id}/admin/api/{self.api_version}/graphql.json"

    async def execute_graphql(self, query: str) -> ShopifyQueryResult:
        """Execute a GraphQL query against the Shopify Admin API."""
        print(f"\n{'='*60}\nExecuting GraphQL query:\n{query}\n{'='*60}")

        headers = {
            "Content-Type": "application/json",
            "X-Shopify-Access-Token": self.access_token
        }

        async with httpx.AsyncClient() as client:
            try:
                response = await client.post(
                    self.base_url,
                    json={"query": query},
                    headers=headers,
                    timeout=30.0
                )

                # Retry on server errors (5xx) or rate limiting (429)
                if response.status_code >= 500 or response.status_code == 429:
                    raise RetryableError(f"HTTP {response.status_code}: {response.text}")

                if response.status_code != 200:
                    logger.error(f"Shopify API error: HTTP {response.status_code} - {response.text[:500]}")
                    return ShopifyQueryResult(
                        query=query,
                        data=None,
                        success=False,
                        error=f"HTTP {response.status_code}: {response.text}"
                    )

                data = response.json()
                print(f"\nShopify API response keys: {data.keys() if data else 'None'}")

                # Log the full response data for debugging
                if data and "data" in data:
                    import json as json_module
                    print(f"\n{'='*60}\nShopify API response data:\n{json_module.dumps(data['data'], indent=2)[:3000]}\n{'='*60}")

                # GraphQL errors (schema errors) - don't retry, they won't succeed
                if "errors" in data:
                    print(f"\n{'!'*60}\nGraphQL ERRORS: {data['errors']}\n{'!'*60}")
                    logger.error(f"GraphQL errors: {data['errors']}")
                    return ShopifyQueryResult(
                        query=query,
                        data=None,
                        success=False,
                        error=str(data["errors"])
                    )

                return ShopifyQueryResult(
                    query=query,
                    data=data.get("data"),
                    success=True
                )

            except httpx.TimeoutException:
                # Timeouts should be retried
                raise RetryableError("Request timed out")
            except httpx.ConnectError:
                # Connection errors should be retried
                raise RetryableError("Failed to connect to Shopify")
            except RetryableError:
                raise  # Re-raise retryable errors
            except Exception as e:
                # Other errors - don't retry
                return ShopifyQueryResult(
                    query=query,
                    data=None,
                    success=False,
                    error=str(e)
                )

    async def get_shop_info(self) -> Dict[str, Any]:
        """Get basic shop information."""
        query = """
        {
          shop {
            name
            email
            myshopifyDomain
            currencyCode
            timezoneOffset
          }
        }
        """
        result = await self.execute_graphql(query)
        return result.data if result.success else {}
