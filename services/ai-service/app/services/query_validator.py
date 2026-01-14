import re
from typing import Optional
from dataclasses import dataclass


@dataclass
class ValidationResult:
    valid: bool
    query: str
    errors: list[str]
    warnings: list[str]
    sanitized_query: Optional[str] = None


class QueryValidator:
    """Validates and sanitizes GraphQL queries for Shopify API."""

    # Allowed root query types for Shopify Admin API
    ALLOWED_ROOT_QUERIES = {
        "products", "product", "productsCount",
        "orders", "order", "ordersCount",
        "customers", "customer", "customersCount",
        "inventoryItems", "inventoryItem", "inventoryLevels",
        "shop", "locations", "location", "collections", "collection",
        "draftOrders", "draftOrder", "fulfillments", "fulfillment"
    }

    # Dangerous patterns that should be blocked
    DANGEROUS_PATTERNS = [
        r"mutation\s*\{",  # Block mutations
        r"__schema",  # Block introspection
        r"__type",
        r"subscription\s*\{",  # Block subscriptions
    ]

    # Maximum query depth to prevent resource exhaustion
    MAX_DEPTH = 10

    # Maximum number of items to fetch
    MAX_FIRST_VALUE = 250

    def __init__(self):
        self.dangerous_regex = [re.compile(p, re.IGNORECASE) for p in self.DANGEROUS_PATTERNS]

    def validate(self, query: str) -> ValidationResult:
        """Validate a GraphQL query."""
        errors = []
        warnings = []
        sanitized = query

        # Check for empty query
        if not query or not query.strip():
            return ValidationResult(
                valid=False,
                query=query,
                errors=["Query cannot be empty"],
                warnings=[]
            )

        # Check for dangerous patterns
        for pattern in self.dangerous_regex:
            if pattern.search(query):
                errors.append(f"Dangerous pattern detected: {pattern.pattern}")

        # Check query depth
        depth = self._calculate_depth(query)
        if depth > self.MAX_DEPTH:
            errors.append(f"Query depth ({depth}) exceeds maximum allowed ({self.MAX_DEPTH})")

        # Check and sanitize 'first' argument values
        sanitized, first_warnings = self._sanitize_first_values(sanitized)
        warnings.extend(first_warnings)

        # Validate root query types
        root_queries = self._extract_root_queries(query)
        invalid_roots = [q for q in root_queries if q not in self.ALLOWED_ROOT_QUERIES]
        if invalid_roots:
            errors.append(f"Invalid root query types: {', '.join(invalid_roots)}")

        # Check for basic syntax
        if not self._has_balanced_braces(query):
            errors.append("Query has unbalanced braces")

        return ValidationResult(
            valid=len(errors) == 0,
            query=query,
            errors=errors,
            warnings=warnings,
            sanitized_query=sanitized if sanitized != query else None
        )

    def _calculate_depth(self, query: str) -> int:
        """Calculate the nesting depth of a query."""
        max_depth = 0
        current_depth = 0

        for char in query:
            if char == '{':
                current_depth += 1
                max_depth = max(max_depth, current_depth)
            elif char == '}':
                current_depth -= 1

        return max_depth

    def _sanitize_first_values(self, query: str) -> tuple[str, list[str]]:
        """Sanitize 'first' argument values to prevent fetching too many items."""
        warnings = []
        pattern = r'first:\s*(\d+)'

        def replace_first(match):
            value = int(match.group(1))
            if value > self.MAX_FIRST_VALUE:
                warnings.append(f"Reduced 'first' value from {value} to {self.MAX_FIRST_VALUE}")
                return f"first: {self.MAX_FIRST_VALUE}"
            return match.group(0)

        sanitized = re.sub(pattern, replace_first, query)
        return sanitized, warnings

    def _extract_root_queries(self, query: str) -> list[str]:
        """Extract root query field names (only top-level fields)."""
        stripped = query.strip()
        if not stripped.startswith('{'):
            return []

        # Find all root-level fields by tracking brace depth
        root_fields = []
        depth = 0
        current_field = ""
        in_field_name = False

        for i, char in enumerate(stripped):
            if char == '{':
                if depth == 1 and current_field:
                    # Clean the field name (remove arguments)
                    field_name = re.match(r'(\w+)', current_field.strip())
                    if field_name:
                        root_fields.append(field_name.group(1))
                    current_field = ""
                depth += 1
            elif char == '}':
                depth -= 1
            elif depth == 1:
                # We're at root level, collect field name characters
                if char.isalnum() or char == '_' or char == '(' or char == ')' or char == ':' or char == ' ':
                    current_field += char

        return root_fields

    def _has_balanced_braces(self, query: str) -> bool:
        """Check if query has balanced braces."""
        count = 0
        for char in query:
            if char == '{':
                count += 1
            elif char == '}':
                count -= 1
            if count < 0:
                return False
        return count == 0

    def sanitize_for_logging(self, query: str) -> str:
        """Sanitize query for safe logging (remove potential sensitive data)."""
        # Remove any string values that might contain sensitive data
        sanitized = re.sub(r'"[^"]*"', '"***"', query)
        return sanitized[:500] + "..." if len(sanitized) > 500 else sanitized


# Global instance
_validator_instance: Optional[QueryValidator] = None


def get_query_validator() -> QueryValidator:
    """Get or create the global query validator instance."""
    global _validator_instance
    if _validator_instance is None:
        _validator_instance = QueryValidator()
    return _validator_instance
