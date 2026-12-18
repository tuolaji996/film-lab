# frozen_string_literal: true

require 'json'
require 'rack'
require 'uri'

# Rack API on the private socket behind Nginx. All requests share one queue.
class FilmApp
  SECURITY_HEADERS = {
    'cache-control' => 'no-store',
    'x-content-type-options' => 'nosniff',
    'cross-origin-resource-policy' => 'same-origin',
    'content-security-policy' => "default-src 'self'; style-src 'self' 'unsafe-inline'; " \
                                 "img-src 'self' data: blob:; media-src 'self' blob:; " \
                                 "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
  }.freeze

  ASSETS = {
    '/index.html' => 'text/html',
    '/app.js' => 'text/javascript',
    '/i18n.js' => 'text/javascript',
    '/style.css' => 'text/css'
  }.freeze

  # Keep the validated descriptor open until the response finishes. A pathname
  # could be replaced after the export check, so never give Puma a to_path.
  class VideoBody
    def initialize(file, range)
      @file = file
      @range = range
    end

    def each
      @file.seek(@range.begin)
      left = @range.size
      while left.positive?
        data = @file.read([left, 256 * 1024].min)
        break unless data

        left -= data.bytesize
        yield data
      end
    ensure
      close
    end

    def close
      @file.close unless @file.closed?
    end
  end

  def initialize(queue)
    @queue = queue
  end

  def call(env)
    status, headers, body = route(Rack::Request.new(env))
    if env['REQUEST_METHOD'] == 'HEAD'
      body.close if body.respond_to?(:close)
      body = []
    end
    [status, SECURITY_HEADERS.merge(headers), body]
  end

  private

  def route(request)
    host = request.get_header('HTTP_HOST')
    return error(400, 'Invalid host') unless /\A(?:127\.0\.0\.1|localhost)(?::\d+)?\z/.match?(host)

    if request.get? || request.head?
      return read(request)
    end

    origin = request.get_header('HTTP_ORIGIN')
    site = request.get_header('HTTP_SEC_FETCH_SITE')
    return error(403, 'Local requests only') if origin && origin != "http://#{host}"
    return error(403, 'Local requests only') if site && !%w[same-origin none].include?(site)

    path = request.path_info
    if request.post? && path == '/api/jobs'
      upload(request)
    elsif request.post? && (match = %r{\A/api/jobs/([0-9a-f]{32})/reuse\z}.match(path))
      json(@queue.reuse(match[1], options(query(request))))
    elsif request.delete? && (match = %r{\A/api/jobs/([0-9a-f]{32})\z}.match(path))
      json(@queue.delete(match[1]))
    else
      error(404, '任務不存在')
    end
  rescue FilmQueue::Error => e
    error(e.status, e.message)
  rescue Errno::ENOSPC, Errno::EDQUOT
    error(507, '空間不足，需保留至少 2 GiB')
  rescue SystemCallError
    error(400, '資料夾名稱無效')
  end

  def read(request)
    path = request.path_info
    case path
    when '/api/jobs'
      json(@queue.capabilities.merge('jobs' => @queue.jobs, 'free_gb' => @queue.free_gb,
                                     'upload_bytes' => @queue.upload_bytes,
                                     'storage' => @queue.storage))
    when %r{\A/api/jobs/([0-9a-f]{32})/(video|download)\z}
      video(request, Regexp.last_match(1), Regexp.last_match(2))
    else
      path = '/index.html' if path == '/'
      mime = ASSETS[path]
      return error(404, 'Not found') unless mime

      file = File.join(__dir__, 'web', path)
      data = File.open(file, File::RDONLY | File::NOFOLLOW, &:read)
      response(200, "#{mime}; charset=utf-8", data)
    end
  end

  def query(request)
    # Never parse a video body as form data. Reject duplicate query keys.
    params = Rack::Utils.parse_query(request.query_string)
    unless params.values.all? { |v| v.is_a?(String) && v.valid_encoding? && !v.include?("\0") }
      raise ArgumentError
    end
    params
  rescue ArgumentError, RangeError
    raise FilmQueue::Error.new(400, 'Invalid query')
  end

  def options(params)
    mode = params.fetch('mode', 'auto')
    scale = params.fetch('scale', '1080p')
    duration = params.fetch('duration', '5')
    start = params.fetch('start', '0')
    face = params.fetch('face', 'false').downcase
    unless %w[auto fast vsr gl vk].include?(mode) && %w[720p 1080p 4x].include?(scale) &&
           %w[0 5 60].include?(duration) && /\A\d+\z/.match?(start) && start.to_i <= 864_000 &&
           %w[1 0 true false on off yes no t f y n].include?(face)
      raise FilmQueue::Error.new(422, 'Invalid restoration settings')
    end

    info = @queue.capabilities
    mode = info['modes'].first if mode == 'auto'
    enhance = %w[1 true on yes t y].include?(face)
    unless info['modes'].include?(mode) && (!enhance || info['face_available'])
      raise FilmQueue::Error.new(400, '模型尚未安裝')
    end

    { 'mode' => mode, 'scale' => scale, 'face' => enhance, 'duration' => duration.to_i,
      'start' => duration == '0' ? 0 : start.to_i, 'folder' => params.fetch('folder', '') }
  end

  def upload(request)
    params = query(request)
    name = File.basename(params.fetch('name', '').tr('\\', '/')).strip[0, 220]
    return error(400, '缺少檔名') if name.empty? || %w[. .. /].include?(name) || name.match?(/[[:cntrl:]]/)
    return error(415, '請選擇影片檔') unless request.media_type == 'application/octet-stream'
    # The private Nginx proxy overwrites this header on every request.
    path = request.get_header('HTTP_X_FILM_BODY')
    return error(400, '無法上傳空檔案') if path.to_s.empty?

    json(@queue.upload(name, options(params), path))
  end

  def video(request, key, action)
    job, file = @queue.video(key)
    size = file.stat.size
    disposition = action == 'download' ? 'attachment' : 'inline'
    stem = File.basename(job.fetch('name'), '.*')[0, 60]
    name = URI.encode_www_form_component("#{stem}-restored.mp4").gsub('+', '%20')
    headers = { 'content-type' => 'video/mp4', 'accept-ranges' => 'bytes',
                'content-disposition' => "#{disposition}; filename*=UTF-8''#{name}" }

    # Browsers seek with a single byte range. Ignore multipart requests and
    # unverified If-Range conditions and return the complete representation.
    range = request.get_header('HTTP_RANGE')
    if !request.get_header('HTTP_IF_RANGE') && /\Abytes=(?:\d+-\d*|-\d+)\z/.match?(range)
      ranges = Rack::Utils.get_byte_ranges(range, size)
      if ranges == []
        file.close
        return [416, { 'content-range' => "bytes */#{size}", 'content-length' => '0' }, []]
      end
      part = ranges&.first
    end
    headers['content-range'] = "bytes #{part.begin}-#{part.end}/#{size}" if part
    selected = part || (0...size)
    headers['content-length'] = selected.size.to_s
    [part ? 206 : 200, headers, VideoBody.new(file, selected)]
  rescue StandardError
    file&.close
    raise
  end

  def response(status, type, data)
    [status, { 'content-type' => type, 'content-length' => data.bytesize.to_s }, [data]]
  end

  def json(data, status = 200)
    response(status, 'application/json', JSON.generate(data))
  end

  def error(status, detail)
    json({ 'detail' => detail }, status)
  end
end
