# frozen_string_literal: true

# Model files stay out of the web tree and are downloaded only for a portrait job.
require 'digest/sha2'
require 'net/http'
require 'openssl'
require 'tempfile'
require 'uri'
require_relative 'storage'

module FaceModels
  class Error < StandardError; end

  YUNET = 'opencv/opencv_zoo/f12e12798e8314f7c074a6656816c048dcc95b7a/models/face_detection_yunet/'
  # Fetch both licenses first.
  ASSETS = [
    ['face-yunet-LICENSE', 1085,
     'c83b8120c50ccbd4c4f96edf53141bdd566ebb8f8e9227e415326aa1b1aba958',
     "https://raw.githubusercontent.com/#{YUNET}LICENSE"],
    ['codeformer-LICENSE', 1717,
     'cfd654022bdc44fdd809670d50239bcb1ebf2f4a661dca7e328f93c269538246',
     'https://raw.githubusercontent.com/sczhou/CodeFormer/b33cc7d639d6545bfcccc7e0bc6ae51f24e79c2b/LICENSE'],
    ['face_detection_yunet_2023mar.onnx', 232_589,
     '8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4',
     "https://media.githubusercontent.com/media/#{YUNET}face_detection_yunet_2023mar.onnx"],
    ['codeformer.onnx', 376_951_650,
     '21710e7ab61c82683576c428e9c1b6fe1ed419586b7b39e394c3449c294b550f',
     'https://github.com/facefusion/facefusion-assets/releases/download/models-3.0.0/codeformer.onnx']
  ].each(&:freeze).freeze
  RESERVE = Storage::RESERVE
  READ_FLAGS = File::RDONLY | File::NOFOLLOW | File::NONBLOCK
  FALLBACK = File.join(__dir__, 'models')
  @verified = {}
  @mutex = Mutex.new

  class << self
    def ready?
      !located.nil?
    end

    def ensure!(&notify)
      existing = located
      return existing if existing

      notify&.call('face_download')
      target = cache
      # The caller supervises this process. On cancellation the kernel releases
      # flock, and the next writer removes only this installer's stale temps.
      with_directory(target, true) do |dir|
        File.open(File.join(dir, '.face.lock'), File::RDWR | File::CREAT | File::NOFOLLOW, 0o600) do |lock|
          raise Error, 'face_integrity' unless lock.stat.file?
          lock.flock(File::LOCK_EX)
          Dir.glob('.face-download-*.part', base: dir).each { |name| File.unlink(File.join(dir, name)) }
          install(dir, &notify)
        end
      end
      raise Error, 'face_integrity' unless complete?(target)
      notify&.call('face_download:100')
      target
    rescue Errno::ENOSPC, Errno::EDQUOT
      raise Error, 'face_space'
    rescue Errno::ELOOP, Errno::ENOTDIR
      raise Error, 'face_integrity'
    rescue SystemCallError, IOError, SocketError, Timeout::Error, URI::Error,
           OpenSSL::SSL::SSLError, Net::HTTPBadResponse, Net::ProtocolError
      raise Error, 'face_download_failed'
    end

    private

    def cache
      data = ENV['FILM_DATA'].to_s
      File.expand_path('models', data.empty? ? File.join(__dir__, 'film-data') : data)
    end

    def located
      [cache, ENV['FILM_MODEL_ROOT'], FALLBACK].compact.reject(&:empty?).map { |p| File.expand_path(p) }
                                              .uniq.find { |path| complete?(path) }
    end

    # Pin each directory as we walk it. No component of a writable path may
    # redirect the installer through a symlink. Linux /proc is required.
    def with_directory(path, create = false)
      handle = File.open('/', Storage::DIR_FLAGS)
      path.split('/').reject(&:empty?).each do |component|
        child = "/proc/self/fd/#{handle.fileno}/#{component}"
        if create && !File.exist?(child)
          begin
            Dir.mkdir(child, 0o700)
          rescue Errno::EEXIST
            # Validate the existing directory below.
          end
        end
        next_handle = File.open(child, Storage::DIR_FLAGS)
        handle.close
        handle = next_handle
      end
      yield "/proc/self/fd/#{handle.fileno}"
    ensure
      handle&.close
    end

    def complete?(path)
      with_directory(path) do |dir|
        ASSETS.all? { |name, size, sha, _| valid?(File.join(dir, name), size, sha) }
      end
    rescue SystemCallError
      false
    end

    def valid?(file, size, sha)
      File.open(file, READ_FLAGS) do |io|
        stat = io.stat
        return false unless stat.file? && stat.size == size
        # Avoid re-reading a 360 MiB model on every web status poll.
        key = [stat.dev, stat.ino, size, stat.mtime, stat.ctime]
        @mutex.synchronize do
          return true if @verified[sha] == key
          digest = Digest::SHA256.new
          while (chunk = io.read(1024**2))
            digest << chunk
          end
          return false unless digest.hexdigest == sha
          @verified[sha] = key
        end
      end
      true
    rescue Errno::ENOENT
      false
    end

    def available(dir)
      Storage.free(dir)
    end

    def install(dir)
      missing = ASSETS.reject { |name, size, sha, _| valid?(File.join(dir, name), size, sha) }
      total = missing.sum { |asset| asset[1] }
      return if total.zero?
      done = 0
      last = -1
      missing.each do |name, size, sha, url|
        raise Error, 'face_space' if available(dir) < RESERVE + total - done
        fetch(dir, name, size, sha, url) do |bytes|
          percent = [99, (done + bytes) * 100 / total].min
          next if percent <= last
          last = percent
          yield "face_download:#{percent}" if block_given?
        end
        done += size
      end
    end

    def fetch(dir, name, size, sha, url)
      attempts = 0
      begin
        attempts += 1
        Tempfile.create(['.face-download-', '.part'], dir, binmode: true) do |tmp|
          count = 0
          next_space_check = 16 * 1024**2
          digest = Digest::SHA256.new
          stream(URI(url), size) do |chunk|
            count += chunk.bytesize
            raise Error, 'face_integrity' if count > size
            if count >= next_space_check
              raise Error, 'face_space' if available(dir) < RESERVE + size - count + chunk.bytesize
              next_space_check = count + 16 * 1024**2
            end
            digest << chunk
            tmp.write(chunk)
            yield count
          end
          raise Error, 'face_integrity' unless count == size && digest.hexdigest == sha
          tmp.fsync
          File.rename(tmp.path, File.join(dir, name))
        end
      rescue Timeout::Error, SocketError, IOError, Errno::ECONNRESET, Errno::ECONNREFUSED,
             Errno::ETIMEDOUT, Errno::EPIPE
        raise if attempts >= 3
        sleep(2**(attempts - 1))
        retry
      end
    end

    def stream(uri, size, redirects = 5, &write)
      unless uri.is_a?(URI::HTTPS) && uri.host && !uri.userinfo && redirects >= 0
        raise Error, 'face_download_failed'
      end
      client = Net::HTTP.new(uri.host, uri.port)
      client.use_ssl = true
      client.verify_mode = OpenSSL::SSL::VERIFY_PEER
      client.verify_hostname = true
      client.min_version = OpenSSL::SSL::TLS1_2_VERSION
      client.open_timeout = 15
      client.read_timeout = 45
      client.max_retries = 0
      client.ignore_eof = false if client.respond_to?(:ignore_eof=)
      headers = { 'User-Agent' => 'Film-Lab/1.1', 'Accept-Encoding' => 'identity' }
      location = nil
      client.start do |http|
        http.request(Net::HTTP::Get.new(uri.request_uri, headers)) do |response|
          case response.code.to_i
          when 200
            length = response['content-length']
            raise Error, 'face_integrity' if length && length != size.to_s
            response.read_body(&write)
          when 301, 302, 303, 307, 308
            location = response['location']
            raise Error, 'face_download_failed' if location.to_s.empty?
            break # Do not buffer the redirect response body.
          when 408, 429, 500, 502, 503, 504
            raise IOError, 'temporary model server error'
          else
            raise Error, 'face_download_failed'
          end
        end
      end
      stream(uri.merge(location), size, redirects - 1, &write) if location
    end
  end
end
