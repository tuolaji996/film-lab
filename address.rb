# frozen_string_literal: true

require 'ipaddr'

module Address
  def self.validate(host, lan)
    ip = IPAddr.new(host) if host.is_a?(String) && host.match?(/\A[0-9.]+\z/)
    return ip.to_s if ip&.ipv4? && (lan ? ip.private? : ip.loopback?)

    raise ArgumentError, 'Use a private IPv4 address for LAN mode, or loopback without LAN.'
  end
end
