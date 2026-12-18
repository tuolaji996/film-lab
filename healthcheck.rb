# frozen_string_literal: true

require 'net/http'

port = ENV.fetch('FILM_PUBLIC_PORT', '0')
authority = "#{ENV.fetch('FILM_HOST')}:#{port == '0' ? '8080' : port}"
http = Net::HTTP.new('127.0.0.1', 8080, nil)
http.open_timeout = 2
http.read_timeout = 3
response = http.get('/api/jobs', 'Host' => authority)
exit(response.code == '200' || (response.code == '401' && ENV['FILM_LAN'] == '1'))
