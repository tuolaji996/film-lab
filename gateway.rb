# frozen_string_literal: true

require 'tmpdir'
require 'fileutils'
require_relative 'address'

# Puma stays on a private socket. Only Nginx publishes a TCP listener.
module Gateway
  module_function

  def nginx_config(dir)
    lan = ENV['FILM_LAN'] == '1'
    host = Address.validate(ENV.fetch('FILM_HOST', '127.0.0.1'), lan)
    port = Integer(ENV.fetch('FILM_PORT'), 10)
    public_port = Integer(ENV.fetch('FILM_PUBLIC_PORT', port.to_s), 10)
    unless (1024..65535).cover?(port) && (public_port.zero? || (1024..65535).cover?(public_port))
      raise ArgumentError, 'Invalid port'
    end

    listen = ENV['FILM_CONTAINER'] == '1' ? '0.0.0.0' : host
    hosts = host.gsub('.', '[.]')
    hosts = "(#{hosts}|localhost)" unless lan
    ports = public_port.zero? ? '[0-9]+' : public_port
    auth = ''
    if lan
      users = ENV.fetch('FILM_AUTH_FILE')
      raise 'Missing LAN credentials' unless File.file?(users) && File.size?(users)

      File.symlink(File.expand_path(users), File.join(dir, 'users'))
      auth = <<~NGINX
        allow 127.0.0.1;
        allow 10.0.0.0/8;
        allow 172.16.0.0/12;
        allow 192.168.0.0/16;
        deny all;
        auth_basic "Film Lab";
        auth_basic_user_file users;
      NGINX
    end
    <<~NGINX
      worker_processes 1;
      pid nginx.pid;
      error_log stderr warn;
      events { worker_connections 512; }
      http {
        access_log off;
        server_tokens off;
        client_max_body_size 0;
        client_body_timeout 300s;
        client_body_temp_path body;
        proxy_temp_path proxy;
        fastcgi_temp_path fastcgi;
        scgi_temp_path scgi;
        uwsgi_temp_path uwsgi;
        map $http_origin $valid_origin {
          default 0;
          "" 1;
          "~^http://#{hosts}:#{ports}$" 1;
        }
        server {
          listen #{listen}:#{port};
          server_name #{host};
          if ($http_host !~ "^(#{hosts}):#{ports}$") { return 403; }
          if ($valid_origin = 0) { return 403; }
          #{auth}
          location / {
            proxy_http_version 1.1;
            proxy_set_header Host 127.0.0.1;
            proxy_set_header Authorization "";
            proxy_set_header Origin "";
            client_body_in_file_only clean;
            proxy_pass_request_body off;
            proxy_set_header Content-Length "";
            proxy_set_header X-Film-Body $request_body_file;
            proxy_buffering off;
            proxy_read_timeout 600s;
            proxy_send_timeout 600s;
            proxy_pass http://unix:#{dir}/api.sock:;
          }
        }
      }
    NGINX
  end

  def supervise(dir)
    pids = []
    stopping = false
    %w[INT TERM].each { |sig| Signal.trap(sig) { stopping = true } }
    Dir.mkdir(File.join(dir, 'logs'))
    File.write(File.join(dir, 'nginx.conf'), nginx_config(dir))
    nginx = [ENV.fetch('FILM_NGINX', '/usr/sbin/nginx'), '-p', "#{dir}/",
             '-c', 'nginx.conf', '-g', 'daemon off; error_log stderr;']
    # Nginx spools once on the private data volume. The queue hard-links
    # that file before Nginx cleans it at the end of the request.
    uploads = File.join(ENV.fetch('FILM_DATA'), '.buffers')
    FileUtils.mkdir_p(uploads, mode: 0o700)
    raise 'Invalid buffer directory' if File.symlink?(uploads)

    body = File.join(dir, 'body')
    File.symlink(uploads, body)
    system(*nginx, '-t', exception: true)
    socket = File.join(dir, 'api.sock')
    pids << spawn({'FILM_BUFFER_DIR' => body, 'TMPDIR' => uploads, 'RACK_ENV' => 'production'},
                  RbConfig.ruby, '-rpuma/cli', '-e', 'Puma::CLI.new(ARGV).run', '--',
                  '-C', '-', '-w', '0', '-t', '1:6', '-b', "unix://#{socket}", 'config.ru')
    deadline = Process.clock_gettime(Process::CLOCK_MONOTONIC) + 240
    until stopping
      if (pid = Process.waitpid(-1, Process::WNOHANG))
        pids.delete(pid)
        raise "Film Lab subprocess exited (#{$?})" unless stopping
      end
      if pids.length == 1
        raise 'Backend startup timed out' if Process.clock_gettime(Process::CLOCK_MONOTONIC) >= deadline
        pids << spawn(*nginx) if File.socket?(socket)
      end
      sleep 0.2
    end
  ensure
    pids.reverse_each do |pid|
      Process.kill('TERM', pid)
      exited = 100.times.any? do
        sleep 0.1
        Process.waitpid(pid, Process::WNOHANG)
      end
      unless exited
        Process.kill('KILL', pid)
        Process.waitpid(pid)
      end
    rescue Errno::ESRCH, Errno::ECHILD
      next
    end
  end
end

if $PROGRAM_NAME == __FILE__
  Dir.chdir(__dir__)
  File.umask(0o077)
  ENV['FILM_DATA'] ||= File.join(__dir__, 'film-data')
  ENV['LC_ALL'] = 'C.UTF-8'
  Dir.mktmpdir('film-', '/tmp') { |dir| Gateway.supervise(dir) }
end
