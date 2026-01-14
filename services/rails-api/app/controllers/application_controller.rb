class ApplicationController < ActionController::API
  rescue_from StandardError, with: :handle_error

  private

  def handle_error(exception)
    Rails.logger.error("Error: #{exception.message}")
    Rails.logger.error(exception.backtrace.join("\n"))

    render json: {
      error: exception.message,
      status: "error"
    }, status: :internal_server_error
  end
end
