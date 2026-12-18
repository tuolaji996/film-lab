# frozen_string_literal: true

require 'fileutils'
require 'json'
require 'open3'
require 'securerandom'
require_relative 'storage'
require_relative 'face_models'

# One queue owns the jobs directory. The lock also protects open/delete and
# active process registration while Puma serves concurrent requests.
class FilmQueue
  class Error < StandardError
    attr_reader :status

    def initialize(status, message)
      @status = status
      super(message)
    end
  end

  ID = /\A[0-9a-f]{32}\z/
  PYTHON = ENV.fetch('FILM_PYTHON', 'python')
  RENDER = File.join(__dir__, 'render.py')
  INTERRUPTED = '工作程序中斷，請檢查記憶體和可用空間後重試'
  NO_SPACE = '空間不足，需保留至少 2 GiB'

  def initialize
    Storage.setup
    @lease = File.open(File.join(Storage::JOBS, '.worker.lock'),
                       File::CREAT | File::WRONLY | File::NOFOLLOW, 0o600)
    raise 'Another worker owns this jobs directory' unless @lease.flock(File::LOCK_EX | File::LOCK_NB)

    output, check = Open3.capture2(PYTHON, File.join(__dir__, 'capabilities.py'), '--json')
    raise 'Film Lab hardware check failed' unless check.success?

    @capabilities = JSON.parse(output)
    @pending = Thread::Queue.new
    @mutex = Mutex.new
    @idle = ConditionVariable.new
    recover
    @worker = Thread.new { run_queue }
  rescue StandardError
    @lease&.close
    raise
  end

  def shutdown
    @mutex.synchronize do
      @closing = true
      @pending.clear
      @pending.close
      cancel_active if @active
    end
    @worker.join
    @lease.close
  end

  def capabilities
    @capabilities.merge('face_ready' => FaceModels.ready?)
  end

  def storage
    ENV['FILM_STORAGE_LABEL'] || Storage::EXPORT
  end

  def free_gb
    ([Storage.free(Storage::JOBS), Storage.free(Storage::EXPORT)].min / 1e9).round(1)
  end

  def jobs
    @mutex.synchronize do
      Dir.children(Storage::JOBS).filter_map do |key|
        next unless valid?(key)

        job = self.class.read(File.join(Storage::JOBS, key))
        job['folder'] ||= ''
        if job['status'] == 'running' && job['tick']
          job['elapsed'] += [0, Time.now.to_f - job['tick']].max
        end
        job
      end.sort_by { |job| -job['created'] }
    end
  end

  def upload_bytes
    [Storage.free(Storage::JOBS) - Storage::RESERVE, 0].max
  end

  def upload(name, opts, body)
    dir = ENV.fetch('FILM_BUFFER_DIR')
    unless File.dirname(body) == dir && /\A[0-9]{10,}\z/.match?(File.basename(body))
      raise Error.new(400, '無法上傳空檔案')
    end
    stage(opts) do |dest|
      # Accept only Nginx temporary files on our private filesystem.
      info = File.lstat(body)
      raise Error.new(400, '無法上傳空檔案') unless info.file? && info.size.positive?
      raise Error.new(413, NO_SPACE) if Storage.free(Storage::JOBS) < Storage::RESERVE

      File.link(body, dest)
      name
    end
  end

  def reuse(key, opts)
    stage(opts) do |dest|
      @mutex.synchronize do
        path = job_path(key)
        src = File.join(path, 'source')
        raise Error.new(404, '任務不存在') unless File.lstat(src).file?

        File.link(src, dest)
        self.class.read(path).fetch('name')
      end
    rescue Errno::ENOENT
      raise Error.new(404, '任務不存在')
    end
  end

  def delete(key)
    @mutex.synchronize do
      path = job_path(key)
      cancel_active if @active == path
      # Another delete may have finished while this thread waited.
      Storage.discard(path, self.class.read(job_path(key)))
      FileUtils.remove_entry(path)
      { 'ok' => true }
    end
  end

  def video(key)
    @mutex.synchronize do
      path = job_path(key)
      job = self.class.read(path)
      raise Error.new(409, '尚未完成') unless job['status'] == 'done'

      [job, Storage.open_video(path, job)]
    end
  rescue SystemCallError, ArgumentError, JSON::ParserError
    raise Error.new(404, '任務不存在')
  end

  def self.read(path)
    File.open(File.join(path, 'job.json'), File::RDONLY | File::NOFOLLOW | File::NONBLOCK) do |file|
      raise Error.new(404, '任務不存在') unless file.stat.file?

      JSON.parse(file.read)
    end
  end

  def self.save(path, job)
    tmp = File.join(path, 'job.tmp')
    File.open(tmp, File::WRONLY | File::CREAT | File::TRUNC | File::NOFOLLOW, 0o600) do |file|
      file.write(JSON.generate(job))
    end
    File.rename(tmp, File.join(path, 'job.json'))
  end

  # The model installer and renderer share a cancellable process group. The
  # parent never blocks on a network call or downloads into the web root.
  def self.prepare_faces(path)
    job = read(path)
    started = Time.now.to_f
    job['status'] = 'running'
    job['tick'] = started
    ENV['FILM_FACE_MODEL_ROOT'] = FaceModels.ensure! do |detail|
      save(path, job.merge('detail' => detail))
    end.to_s
    save(path, job.merge('elapsed' => job['elapsed'] + Time.now.to_f - started,
                         'tick' => Time.now.to_f, 'detail' => '準備模型及影片'))
    exec(PYTHON, RENDER, path)
  rescue FaceModels::Error => e
    save(path, job.merge('status' => 'error', 'detail' => e.message))
    exit 1
  end

  private

  def valid?(key)
    return false unless ID.match?(key)

    path = File.join(Storage::JOBS, key)
    File.lstat(path).directory? && File.lstat(File.join(path, 'job.json')).file?
  rescue Errno::ENOENT, Errno::ENOTDIR
    false
  end

  def job_path(key)
    raise Error.new(404, '任務不存在') unless valid?(key)

    File.join(Storage::JOBS, key)
  end

  def recover
    Dir.children(Storage::JOBS).sort_by { |key| File.lstat(File.join(Storage::JOBS, key)).mtime }.each do |key|
      path = File.join(Storage::JOBS, key)
      if /\A\.upload-[0-9a-f]{32}\z/.match?(key) && File.lstat(path).directory?
        FileUtils.remove_entry(path)
      elsif valid?(key)
        job = self.class.read(path)
        next unless %w[queued running].include?(job['status'])

        self.class.save(path, job.merge('status' => 'queued', 'detail' => '等待繼續修復'))
        @pending << path
      end
    end
  end

  def stage(opts)
    folder = begin
      Storage.validate_folder(opts.fetch('folder', ''))
    rescue Errno::ENOSPC, Errno::EDQUOT
      raise Error.new(413, NO_SPACE)
    rescue ArgumentError, SystemCallError
      raise Error.new(400, '資料夾名稱無效')
    end

    key = SecureRandom.hex(16)
    tmp = File.join(Storage::JOBS, ".upload-#{key}")
    dest = File.join(Storage::JOBS, key)
    Dir.mkdir(tmp, 0o700)
    begin
      name = yield File.join(tmp, 'source')
      job = opts.merge('id' => key, 'name' => name, 'folder' => folder, 'created' => Time.now.to_f,
                       'status' => 'queued', 'detail' => '等候修復', 'progress' => 0,
                       'faces' => 0, 'frames' => 0, 'width' => 0, 'height' => 0,
                       'seconds' => 0, 'elapsed' => 0)
      self.class.save(tmp, job)
      @mutex.synchronize do
        raise Error.new(503, INTERRUPTED) if @closing

        File.rename(tmp, dest)
        @pending << dest
      end
      job
    ensure
      FileUtils.remove_entry(tmp) if File.directory?(tmp)
    end
  end

  def cancel_active
    path = @active
    @cancelled = true
    begin
      Process.kill('KILL', -@pid) if @pid
    rescue Errno::ESRCH
      # Already exited. Let the worker finish reaping it.
    end
    @idle.wait(@mutex) while @active == path
  end

  def launch(path)
    args = if self.class.read(path)['face']
             [File.readlink('/proc/self/exe'), File.expand_path(__FILE__), path]
           else
             [PYTHON, RENDER, path]
           end
    File.open(File.join(path, 'worker.log'), File::WRONLY | File::CREAT | File::APPEND | File::NOFOLLOW, 0o600) do |log|
      @pid = Process.spawn({ 'TMPDIR' => nil }, *args, chdir: __dir__, pgroup: true,
                           in: File::NULL, out: log, err: log)
    end
  end

  def run_queue
    while (path = @pending.pop)
      begin
        @mutex.synchronize do
          next if @closing || !valid?(File.basename(path))

          @active = path
          @cancelled = false
          launch(path)
        end
        Process.wait(@pid) if @pid
      rescue StandardError => e
        warn "Film Lab worker: #{e.message}"
      ensure
        @mutex.synchronize { finish_active } if @active
      end
    end
  end

  def finish_active
    return if @cancelled || @closing

    job = self.class.read(@active)
    unless %w[done error].include?(job['status'])
      self.class.save(@active, job.merge('status' => 'error', 'detail' => INTERRUPTED))
    end
  rescue StandardError => e
    warn "Film Lab status: #{e.message}"
  ensure
    @active = @pid = nil
    @idle.broadcast
  end
end

FilmQueue.prepare_faces(ARGV.fetch(0)) if $PROGRAM_NAME == __FILE__
