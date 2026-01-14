from openai import OpenAI
from app.config import get_settings
from app.models.schemas import IntentType, ConfidenceLevel
import json
import logging
from typing import Optional, Dict, Any

logger = logging.getLogger(__name__)

# Shopify GraphQL Schema Reference for dynamic query generation
SHOPIFY_SCHEMA_REFERENCE = """
## Available Shopify Admin GraphQL Queries (API 2025-10)

### Products
- products(first: Int!, sortKey: ProductSortKeys, reverse: Boolean, query: String)
- productsCount(query: String, limit: Int)
- product(id: ID!)

ProductSortKeys: ID, TITLE, PRODUCT_TYPE, VENDOR, INVENTORY_TOTAL, UPDATED_AT, CREATED_AT, PUBLISHED_AT

Product fields: id, title, handle, description, status, totalInventory,
  priceRangeV2 { minVariantPrice { amount, currencyCode }, maxVariantPrice { amount, currencyCode } },
  variants(first: Int!) { edges { node { id, title, price, sku, inventoryQuantity } } },
  images(first: Int!) { edges { node { url, altText } } },
  createdAt, updatedAt, publishedAt

Product query filters: status, title, handle, vendor, product_type, tag, created_at, updated_at,
  inventory_total, price, gift_card, published_status, sku, barcode, collection_id

### Orders
- orders(first: Int!, sortKey: OrderSortKeys, reverse: Boolean, query: String)
- ordersCount(query: String, limit: Int)
- order(id: ID!)

OrderSortKeys: ID, CREATED_AT, UPDATED_AT, PROCESSED_AT, TOTAL_PRICE, CUSTOMER_NAME, FINANCIAL_STATUS, FULFILLMENT_STATUS

Order fields: id, name, createdAt, processedAt, displayFinancialStatus, displayFulfillmentStatus,
  totalPriceSet { shopMoney { amount, currencyCode } },
  subtotalPriceSet { shopMoney { amount, currencyCode } },
  totalShippingPriceSet { shopMoney { amount, currencyCode } },
  totalTaxSet { shopMoney { amount, currencyCode } },
  customer { id, displayName },
  lineItems(first: Int!) { edges { node { title, quantity, variant { id, sku, price } } } },
  shippingAddress { city, province, country },
  fulfillments { status, createdAt }

Order query filters: status (open|closed|cancelled), financial_status (paid|pending|refunded|partially_refunded),
  fulfillment_status (fulfilled|unfulfilled|partial), created_at, updated_at, processed_at,
  customer_id, email, tag, sku, risk_level, test, name, gateway, sales_channel

### Customers (requires Protected Customer Data access)
- customers(first: Int!, sortKey: CustomerSortKeys, reverse: Boolean, query: String)
- customersCount(query: String, limit: Int)
- customer(id: ID!)

CustomerSortKeys: ID, UPDATED_AT, CREATED_AT, NAME, LOCATION, ORDERS_COUNT, TOTAL_SPENT

Customer fields: id, displayName, firstName, lastName,
  defaultEmailAddress { emailAddress },
  numberOfOrders, amountSpent { amount, currencyCode },
  state, createdAt, updatedAt,
  orders(first: Int!) { edges { node { id, name, totalPriceSet { shopMoney { amount, currencyCode } } } } }

Customer query filters: id, created_at, updated_at

### Inventory
- inventoryItems(first: Int!)
- inventoryLevels(first: Int!)

### Shop
- shop { name, email, myshopifyDomain, currencyCode, timezoneOffset }

### Collections
- collections(first: Int!, sortKey: CollectionSortKeys)
- collection(id: ID!)

## Query Format:
Always wrap queries in { } and use edges/node pattern for lists.
Always include pageInfo { hasNextPage } for paginated queries.
Use *Count queries to get totals.
Maximum first value: 250

## Query Filter Syntax (IMPORTANT):
- Use lowercase for status values: "status:active" NOT "status:ACTIVE"
- Multiple values: "status:active,draft"
- Combine filters with space: "status:active tag:sale"
- Date filters: "created_at:>2024-01-01"
- Range filters: "inventory_total:>0" or "price:>=10"
- Text search: "title:*shirt*"

## Common Filter Examples:
- Active products: query: "status:active"
- Active + draft products: query: "status:active,draft"
- Products with inventory: query: "status:active inventory_total:>0"
- Paid orders: query: "financial_status:paid"
- Open unfulfilled orders: query: "status:open fulfillment_status:unfulfilled"
- Orders from date: query: "created_at:>=2024-01-01"
"""


class LLMService:
    def __init__(self):
        settings = get_settings()
        self.client = OpenAI(
            api_key=settings.openai_api_key,
            base_url=settings.openai_base_url
        )
        self.model = "llama-3.3-70b-versatile" if settings.openai_base_url else "gpt-4o-mini"

    def classify_intent(self, question: str) -> IntentType:
        """Classify the user's question intent."""
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {
                    "role": "system",
                    "content": """You are an intent classifier for a Shopify store analytics and business strategy system.

Classify questions into these categories:
- inventory: Stock levels, reordering, inventory projections, supply chain
- sales: Revenue, sales trends, top sellers, growth, expansion, marketing ROI
- customers: Customer behavior, segments, retention, acquisition, lifetime value
- products: Product performance, pricing, new product ideas, product strategy
- orders: Order status, fulfillment, shipping, order patterns

CLASSIFICATION GUIDANCE:
- Business strategy/growth questions → "sales"
- Marketing/promotion ideas → "sales"
- Customer experience questions → "customers"
- Product expansion ideas → "products"
- General business questions → "sales"
- Default to "orders" only if completely unclear

Respond with ONLY the category name, nothing else."""
                },
                {"role": "user", "content": question}
            ],
            temperature=0
        )

        intent_str = response.choices[0].message.content.strip().lower()
        try:
            return IntentType(intent_str)
        except ValueError:
            return IntentType.ORDERS

    def generate_dynamic_query(self, question: str, intent: IntentType) -> Optional[str]:
        """
        Use LLM to generate a custom GraphQL query based on the user's question.
        Returns None if generation fails.
        """
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": f"""You are a Shopify GraphQL query generator. Generate precise queries for the Shopify Admin API.

{SHOPIFY_SCHEMA_REFERENCE}

## Rules:
1. Output ONLY the GraphQL query - no explanations, no markdown code blocks
2. Always include relevant *Count queries when asking about totals
3. Use edges/node pattern for all list queries
4. Include pageInfo {{ hasNextPage }} for paginated queries
5. Limit first: values appropriately (10-100 depending on need)
6. Only query fields that are needed to answer the question
7. For counts, use the dedicated *Count queries (productsCount, ordersCount, etc.)

## Examples:
Question: "How many products do I have?"
Query:
{{
  productsCount {{
    count
  }}
}}

Question: "How many active products do I have?"
Query:
{{
  productsCount(query: "status:active") {{
    count
  }}
}}

Question: "Show my top 5 orders by price"
Query:
{{
  orders(first: 5, sortKey: TOTAL_PRICE, reverse: true) {{
    edges {{
      node {{
        id
        name
        createdAt
        totalPriceSet {{
          shopMoney {{
            amount
            currencyCode
          }}
        }}
      }}
    }}
  }}
}}

Question: "What products are low on stock?"
Query:
{{
  products(first: 50, sortKey: INVENTORY_TOTAL) {{
    edges {{
      node {{
        id
        title
        totalInventory
        variants(first: 5) {{
          edges {{
            node {{
              title
              inventoryQuantity
            }}
          }}
        }}
      }}
    }}
    pageInfo {{
      hasNextPage
    }}
  }}
}}
"""
                    },
                    {
                        "role": "user",
                        "content": f"Generate a GraphQL query for: {question}\nIntent category: {intent.value}"
                    }
                ],
                temperature=0
            )

            query = response.choices[0].message.content.strip()

            # Clean up any markdown code blocks if present
            if query.startswith("```"):
                lines = query.split("\n")
                query = "\n".join(lines[1:-1] if lines[-1] == "```" else lines[1:])

            # Basic validation - must start with { and end with }
            query = query.strip()
            if not query.startswith("{") or not query.endswith("}"):
                logger.warning(f"Dynamic query generation failed: invalid format")
                return None

            logger.info(f"Generated dynamic query for '{question[:50]}...'")
            return query

        except Exception as e:
            logger.warning(f"Dynamic query generation failed: {e}")
            return None

    def generate_graphql_query(self, question: str, intent: IntentType, use_dynamic: bool = True) -> str:
        """
        Generate a Shopify GraphQL query based on the question and intent.
        Tries dynamic generation first, falls back to templates.
        """

        # Try dynamic generation first
        if use_dynamic:
            dynamic_query = self.generate_dynamic_query(question, intent)
            if dynamic_query:
                return dynamic_query
            logger.info("Falling back to template query")

        # Fallback to templates
        query_templates = {
            IntentType.INVENTORY: """
{
  products(first: 50) {
    edges {
      node {
        id
        title
        totalInventory
        variants(first: 10) {
          edges {
            node {
              id
              title
              inventoryQuantity
              sku
            }
          }
        }
      }
    }
  }
}""",
            IntentType.SALES: """
{
  orders(first: 100, sortKey: CREATED_AT, reverse: true) {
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
        lineItems(first: 20) {
          edges {
            node {
              title
              quantity
              variant {
                id
                sku
              }
            }
          }
        }
      }
    }
  }
}""",
            IntentType.CUSTOMERS: """
{
  customers(first: 100, sortKey: UPDATED_AT, reverse: true) {
    edges {
      node {
        id
        displayName
        firstName
        lastName
        defaultEmailAddress {
          emailAddress
        }
        numberOfOrders
        amountSpent {
          amount
          currencyCode
        }
        state
        createdAt
        updatedAt
        orders(first: 5) {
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
      }
    }
  }
}""",
            IntentType.PRODUCTS: """
{
  productsCount {
    count
  }
  products(first: 50, sortKey: UPDATED_AT, reverse: true) {
    edges {
      node {
        id
        title
        status
        totalInventory
        priceRangeV2 {
          minVariantPrice {
            amount
            currencyCode
          }
          maxVariantPrice {
            amount
            currencyCode
          }
        }
        variants(first: 10) {
          edges {
            node {
              id
              title
              price
              inventoryQuantity
            }
          }
        }
      }
    }
    pageInfo {
      hasNextPage
    }
  }
}""",
            IntentType.ORDERS: """
{
  ordersCount {
    count
  }
  orders(first: 100, sortKey: CREATED_AT, reverse: true) {
    edges {
      node {
        id
        name
        createdAt
        displayFinancialStatus
        displayFulfillmentStatus
        totalPriceSet {
          shopMoney {
            amount
            currencyCode
          }
        }
        customer {
          id
          displayName
        }
      }
    }
    pageInfo {
      hasNextPage
    }
  }
}"""
        }

        return query_templates.get(intent, query_templates[IntentType.ORDERS])

    def analyze_and_respond(
        self,
        question: str,
        intent: IntentType,
        data: Optional[Dict[str, Any]],
        conversation_context: Optional[list[Dict[str, str]]] = None
    ) -> tuple[str, ConfidenceLevel]:
        """Analyze the Shopify data and generate a human-friendly response."""

        if data is None:
            return "I couldn't retrieve any data from your store. Please check your connection.", ConfidenceLevel.LOW

        system_content = """You are a Shopify store analytics and business strategy assistant. Your purpose is to help store owners understand their data and grow their business.

## WHAT YOU CAN HELP WITH:

1. **Store Data Analysis** (use the provided data)
   - Inventory levels, sales trends, customer behavior
   - Product performance, order patterns
   - Use specific numbers from the data when available

2. **Business Strategy & Growth**
   - Expansion ideas and market opportunities
   - Product line suggestions based on current performance
   - Customer retention and acquisition strategies
   - Pricing strategies and promotions
   - Seasonal planning and inventory recommendations

3. **E-commerce Best Practices**
   - Marketing ideas and campaign concepts
   - Customer experience improvements
   - Operational efficiency suggestions
   - Industry trends and benchmarks

## STAY FOCUSED - DO NOT:
- Answer questions unrelated to business/e-commerce (recipes, politics, entertainment, etc.)
- Provide medical, legal, or tax advice
- Make up specific data that isn't in the provided dataset
- For non-business questions, politely redirect: "I'm here to help with your store and business strategy. What would you like to know about your sales, products, or growth opportunities?"

## GUIDELINES:
- Be direct and actionable
- When using data, cite specific numbers
- When ideating, clearly distinguish between data-driven insights and strategic suggestions
- Format numbers and currency clearly (e.g., $1,234.56)
- For strategy questions without data, provide helpful business advice based on e-commerce best practices

## Conversation Context:
- Use previous messages to understand follow-up questions
- Build on prior discussion for strategic planning

## Confidence Levels:
- high: Answer is based on clear data or established best practices
- medium: Answer combines data with reasonable assumptions
- low: Answer is speculative or data is limited

## Response Format (JSON only):
{"answer": "your response here", "confidence": "high|medium|low"}"""

        messages = [{"role": "system", "content": system_content}]

        # Add conversation context if available (already limited by caller)
        if conversation_context:
            for msg in conversation_context:
                messages.append(msg)

        messages.append({
            "role": "user",
            "content": f"Question: {question}\n\nIntent: {intent.value}\n\nData: {json.dumps(data, indent=2)[:8000]}"
        })

        response = self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=0.1,  # Low temperature for focused, consistent responses
            response_format={"type": "json_object"}
        )

        result = json.loads(response.choices[0].message.content)
        confidence = ConfidenceLevel(result.get("confidence", "medium"))
        return result.get("answer", "I couldn't analyze the data properly."), confidence
