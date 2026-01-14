class AuthController < ApplicationController
  def shopify
    shop = params[:shop]

    unless shop.present?
      render json: { error: "Shop parameter required" }, status: :bad_request
      return
    end

    shop = sanitize_shop_name(shop)
    auth_url = build_auth_url(shop)

    render json: { auth_url: auth_url }
  end

  def callback
    shop = params[:shop]
    code = params[:code]

    unless shop.present? && code.present?
      render json: { error: "Missing shop or code parameter" }, status: :bad_request
      return
    end

    begin
      access_token = exchange_code_for_token(shop, code)

      store = Store.find_or_initialize_by(shop_domain: shop)
      store.access_token = access_token
      store.installed_at = Time.current
      store.save!

      redirect_to "#{frontend_url}?shop=#{shop}&connected=true", allow_other_host: true
    rescue StandardError => e
      Rails.logger.error("OAuth callback error: #{e.message}")
      redirect_to "#{frontend_url}?error=#{CGI.escape(e.message)}", allow_other_host: true
    end
  end

  def omniauth_callback
    auth = request.env['omniauth.auth']

    if auth.nil?
      redirect_to "#{frontend_url}?error=authentication_failed", allow_other_host: true
      return
    end

    shop = auth.uid
    access_token = auth.credentials.token

    store = Store.find_or_initialize_by(shop_domain: shop)
    store.access_token = access_token
    store.installed_at = Time.current
    store.save!

    redirect_to "#{frontend_url}?shop=#{shop}&connected=true", allow_other_host: true
  rescue StandardError => e
    Rails.logger.error("OmniAuth callback error: #{e.message}")
    redirect_to "#{frontend_url}?error=#{CGI.escape(e.message)}", allow_other_host: true
  end

  private

  def sanitize_shop_name(shop)
    shop = shop.gsub(/\s/, "")
    shop = shop.gsub(%r{^https?://}, "")  # Remove http:// or https://
    shop = shop.gsub(%r{/$}, "")          # Remove trailing slash
    shop = "#{shop}.myshopify.com" unless shop.include?("myshopify.com")
    shop
  end

  def build_auth_url(shop)
    scopes = "read_products,read_orders,read_customers,read_inventory,read_analytics"
    redirect_uri = "#{ENV.fetch('HOST', 'http://localhost:3000')}/auth/shopify/callback"

    "https://#{shop}/admin/oauth/authorize?" \
      "client_id=#{ENV['SHOPIFY_API_KEY']}&" \
      "scope=#{scopes}&" \
      "redirect_uri=#{CGI.escape(redirect_uri)}&" \
      "state=#{SecureRandom.hex(16)}"
  end

  def exchange_code_for_token(shop, code)
    response = HTTParty.post(
      "https://#{shop}/admin/oauth/access_token",
      body: {
        client_id: ENV["SHOPIFY_API_KEY"],
        client_secret: ENV["SHOPIFY_API_SECRET"],
        code: code
      }
    )

    raise "Failed to get access token: #{response.body}" unless response.success?

    JSON.parse(response.body)["access_token"]
  end

  def frontend_url
    ENV.fetch("FRONTEND_URL", "http://localhost:8080")
  end
end
