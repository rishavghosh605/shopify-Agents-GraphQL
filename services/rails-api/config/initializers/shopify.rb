# Shopify API configuration
# We use manual OAuth flow, so minimal setup is needed
ShopifyAPI::Context.setup(
  api_key: ENV.fetch("SHOPIFY_API_KEY", ""),
  api_secret_key: ENV.fetch("SHOPIFY_API_SECRET", ""),
  scope: "read_products,read_orders,read_customers,read_inventory",
  host: ENV.fetch("HOST", "http://localhost:3000"),
  is_embedded: false,
  api_version: "2025-10",
  is_private: false
)
