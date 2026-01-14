class CreateStores < ActiveRecord::Migration[7.1]
  def change
    create_table :stores do |t|
      t.string :shop_domain, null: false
      t.text :access_token
      t.datetime :installed_at

      t.timestamps
    end

    add_index :stores, :shop_domain, unique: true
  end
end
