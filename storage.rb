# frozen_string_literal: true

# Linux storage shared with the renderer. Export receipts are private to a job.
require 'fileutils'
require 'fiddle'
require 'json'

module Storage
  module_function

  ROOT = __dir__
  DATA = File.expand_path(ENV['FILM_DATA'].to_s.empty? ? ROOT : ENV['FILM_DATA'])
  JOBS = File.join(DATA, 'jobs')
  EXPORT = File.expand_path(ENV['FILM_EXPORT'].to_s.empty? ? File.join(DATA, 'exports') : ENV['FILM_EXPORT'])
  RESERVE = 2 * 1024**3
  # Linux amd64 O_DIRECTORY. Pin each directory before looking up a child.
  DIR_FLAGS = File::RDONLY | File::NOFOLLOW | 0o200000
  READ_FLAGS = File::RDONLY | File::NOFOLLOW | File::NONBLOCK
  STATVFS = Fiddle::Function.new(Fiddle::Handle::DEFAULT['statvfs'],
                                 [Fiddle::TYPE_VOIDP, Fiddle::TYPE_VOIDP], Fiddle::TYPE_INT)

  def free(path)
    # On Linux amd64, struct statvfs starts with five unsigned long fields.
    # f_bavail excludes blocks reserved for the superuser.
    buffer = "\0" * 256
    raise SystemCallError.new('statvfs', Fiddle.last_error) unless STATVFS.call(path, buffer).zero?

    _, fragment_size, _, _, available = buffer.unpack('L!5')
    fragment_size * available
  end

  # Resolve existing parents as well as the final component before mkdir.
  def canonical(path)
    return File.realpath(path) if File.exist?(path) || File.symlink?(path)

    File.join(canonical(File.dirname(path)), File.basename(path))
  end
  private_class_method :canonical

  def within?(child, parent)
    child == parent || child.start_with?(File.join(parent, ''))
  end
  private_class_method :within?

  def setup
    jobs, exports = [JOBS, EXPORT].map { |path| canonical(path) }
    web = File.realpath(File.join(ROOT, 'web'))
    if within?(jobs, web) || within?(exports, web)
      raise ArgumentError, 'Choose a data directory outside web/'
    end
    if File.symlink?(JOBS) || File.symlink?(EXPORT) || within?(jobs, exports) || within?(exports, jobs)
      raise ArgumentError, 'Job and export directories must be separate'
    end

    [JOBS, EXPORT].each { |path| FileUtils.mkdir_p(path, mode: 0o700) }
  end

  def label(value)
    raise ArgumentError, '資料夾名稱無效' unless value.is_a?(String) && value.valid_encoding?

    name = value.unicode_normalize(:nfc)
    unless name.match?(/\A[\p{L}\p{N}_ -]{0,64}\z/) && name.bytesize <= 255
      raise ArgumentError, '資料夾名稱無效'
    end
    name.strip
  end

  def pinned(path)
    File.open(path, DIR_FLAGS) { |dir| yield "/proc/self/fd/#{dir.fileno}" }
  end
  private_class_method :pinned

  def directory(folder, create: false)
    folder = label(folder)
    pinned(EXPORT) do |root|
      return yield(root) if folder.empty?

      child = File.join(root, folder)
      if create
        begin
          Dir.mkdir(child, 0o700)
        rescue Errno::EEXIST
          # O_NOFOLLOW and O_DIRECTORY below also check pre-existing children.
        end
      end
      pinned(child) { |dir| yield dir }
    end
  end

  def validate_folder(folder)
    name = label(folder)
    directory(name, create: true) { |dir| raise Errno::ENOSPC if free(dir) < RESERVE }
    name
  end

  def filename(path, job)
    id = File.basename(path)
    raise ArgumentError, 'Invalid job ID' unless id.match?(/\A[0-9a-f]{32}\z/) && job['id'] == id

    # Match pathlib.Path.stem in the Python 3.12 renderer, including dotfiles.
    stem = job.fetch('name').split('/').last.to_s
    dot = stem.rindex('.')
    stem = stem[0...dot] if dot && dot.positive? && dot < stem.length - 1
    stem = stem.gsub(/[^\p{L}\p{N}_ -]+/, '_')[0, 48].strip
    "#{stem.empty? ? 'film' : stem}-#{id}.mp4"
  end

  def identity(info)
    [info.dev, info.ino, info.size, info.mtime.to_i * 1_000_000_000 + info.mtime.nsec]
  end

  def receipt(dir)
    File.open(File.join(dir, 'export.json'), READ_FLAGS) do |file|
      raise ArgumentError, 'Invalid export receipt' unless file.stat.file? && file.size.between?(1, 256)

      saved = JSON.parse(file.read(257))
      unless saved.is_a?(Array) && [2, 4].include?(saved.size) && saved.all?(Integer)
        raise ArgumentError, 'Invalid export receipt'
      end
      saved
    end
  rescue Errno::ENOENT
    nil
  rescue JSON::ParserError
    raise ArgumentError, 'Invalid export receipt'
  end
  private_class_method :receipt

  def discard(path, job)
    pinned(path) do |dir|
      saved = receipt(dir)
      next unless saved

      name = filename(path, job)
      begin
        directory(job.fetch('folder', '')) do |folder|
          target = File.join(folder, name)
          info = File.lstat(target)
          # Two fields identify an interrupted copy, four a finished export.
          File.unlink(target) if info.file? && saved == identity(info).first(saved.size)
        end
      rescue Errno::ENOENT, Errno::ENOTDIR, Errno::ELOOP
        # The user may have already moved the export or replaced its directory.
      end
      File.unlink(File.join(dir, 'export.json'))
    end
  end

  def open_video(path, job)
    pinned(path) do |dir|
      saved = receipt(dir)
      file = if saved
               name = filename(path, job)
               directory(job.fetch('folder', '')) { |folder| File.open(File.join(folder, name), READ_FLAGS) }
             else
               File.open(File.join(dir, 'output.mp4'), READ_FLAGS) # Legacy jobs
             end
      info = file.stat
      unless info.file? && (!saved || saved == identity(info))
        file.close
        raise Errno::ENOENT
      end
      file.binmode # The HTTP response owns this descriptor until it finishes.
    end
  end
end
