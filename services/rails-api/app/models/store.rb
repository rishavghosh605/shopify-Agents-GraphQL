class Store < ApplicationRecord
  has_many :request_logs, dependent: :destroy

  validates :shop_domain, presence: true, uniqueness: true
  # Note: In production, use Rails encrypted credentials for access_token
end
