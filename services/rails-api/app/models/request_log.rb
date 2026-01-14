class RequestLog < ApplicationRecord
  belongs_to :store

  validates :question, presence: true
end
