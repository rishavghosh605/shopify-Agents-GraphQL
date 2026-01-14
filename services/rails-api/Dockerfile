FROM ruby:3.2-slim

RUN apt-get update -qq && \
    apt-get install -y build-essential libpq-dev libyaml-dev nodejs git && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /rails

COPY Gemfile ./
RUN bundle lock --add-platform x86_64-linux && bundle install

COPY . .

EXPOSE 3000

CMD ["rails", "server", "-b", "0.0.0.0"]
