Rails.application.config.secret_key_base = ENV.fetch("SECRET_KEY_BASE") {
  if Rails.env.development? || Rails.env.test?
    "development_secret_key_base_for_local_use_only_change_in_production"
  else
    raise "SECRET_KEY_BASE environment variable must be set in production"
  end
}
