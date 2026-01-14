module Api
  module V1
    class QuestionsController < ApplicationController
      def create
        store_id = params[:store_id]
        question = params[:question]
        session_id = params[:session_id]

        unless store_id.present? && question.present?
          render json: { error: "store_id and question are required" }, status: :bad_request
          return
        end

        store = Store.find_by(shop_domain: store_id)

        unless store&.access_token.present?
          render json: {
            error: "Store not connected. Please connect your Shopify store first.",
            auth_url: build_auth_url(store_id)
          }, status: :unauthorized
          return
        end

        log_request(store, question)

        response = call_ai_service(store_id, question, store.access_token, session_id)

        if response[:success]
          render json: {
            answer: response[:answer],
            confidence: response[:confidence],
            intent: response[:intent],
            store_id: store_id,
            session_id: response[:session_id]
          }
        else
          render json: { error: response[:error] }, status: :service_unavailable
        end
      end

      private

      def call_ai_service(store_id, question, access_token, session_id = nil)
        ai_service_url = ENV.fetch("AI_SERVICE_URL", "http://ai-service:8000")

        body = {
          store_id: store_id,
          question: question,
          access_token: access_token
        }
        body[:session_id] = session_id if session_id.present?

        response = HTTParty.post(
          "#{ai_service_url}/analyze",
          headers: { "Content-Type" => "application/json" },
          body: body.to_json,
          timeout: 60
        )

        if response.success?
          parsed = JSON.parse(response.body)
          {
            success: true,
            answer: parsed["answer"],
            confidence: parsed["confidence"],
            intent: parsed["intent"],
            session_id: parsed["session_id"]
          }
        else
          { success: false, error: "AI service error: #{response.body}" }
        end
      rescue StandardError => e
        { success: false, error: "Failed to connect to AI service: #{e.message}" }
      end

      def log_request(store, question)
        RequestLog.create!(
          store: store,
          question: question,
          requested_at: Time.current
        )
      rescue StandardError => e
        Rails.logger.warn("Failed to log request: #{e.message}")
      end

      def build_auth_url(shop)
        scopes = "read_products,read_orders,read_customers,read_inventory"
        redirect_uri = "#{ENV.fetch('HOST', 'http://localhost:3000')}/auth/shopify/callback"

        "https://#{shop}/admin/oauth/authorize?" \
          "client_id=#{ENV['SHOPIFY_API_KEY']}&" \
          "scope=#{scopes}&" \
          "redirect_uri=#{CGI.escape(redirect_uri)}"
      end
    end
  end
end
