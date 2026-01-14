Rails.application.routes.draw do
  get "health", to: "health#show"

  # Shopify OAuth routes
  get "/auth/shopify", to: "auth#shopify"
  get "/auth/shopify/callback", to: "auth#callback"
  get "/auth/:provider/callback", to: "auth#omniauth_callback"

  namespace :api do
    namespace :v1 do
      # Main analytics endpoint
      post "questions", to: "questions#create"

      # Store management
      resources :stores, only: [:index, :show] do
        member do
          get :verify
        end
      end
    end
  end

  root to: "health#show"
end
