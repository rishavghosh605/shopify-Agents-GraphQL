class CreateRequestLogs < ActiveRecord::Migration[7.1]
  def change
    create_table :request_logs do |t|
      t.references :store, null: false, foreign_key: true
      t.text :question, null: false
      t.text :response
      t.datetime :requested_at

      t.timestamps
    end
  end
end
