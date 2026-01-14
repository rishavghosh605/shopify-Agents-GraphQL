module Api
  module V1
    class StoresController < ApplicationController
      def index
        stores = Store.all.map do |store|
          {
            id: store.id,
            shop_domain: store.shop_domain,
            connected: store.access_token.present?,
            installed_at: store.installed_at
          }
        end

        render json: { stores: stores }
      end

      def show
        store = Store.find_by(shop_domain: params[:id])

        unless store
          render json: { error: "Store not found" }, status: :not_found
          return
        end

        render json: {
          id: store.id,
          shop_domain: store.shop_domain,
          connected: store.access_token.present?,
          installed_at: store.installed_at
        }
      end

      def verify
        store = Store.find_by(shop_domain: params[:id])

        unless store&.access_token.present?
          render json: { verified: false, error: "Store not connected" }, status: :ok
          return
        end

        verified = verify_shopify_connection(store)

        render json: { verified: verified, shop_domain: store.shop_domain }
      end

      private

      def verify_shopify_connection(store)
        response = HTTParty.get(
          "https://#{store.shop_domain}/admin/api/2024-01/shop.json",
          headers: { "X-Shopify-Access-Token" => store.access_token }
        )
        response.success?
      rescue StandardError
        false
      end
    end
  end
end
