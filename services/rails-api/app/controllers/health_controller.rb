class HealthController < ApplicationController
  def show
    render json: {
      status: "healthy",
      service: "rails-api",
      timestamp: Time.current.iso8601
    }
  end
end
