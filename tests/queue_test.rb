# frozen_string_literal: true

# Run with ruby tests/queue_test.rb. No network, video codecs or GPU required.
require 'fileutils'
require 'timeout'
require 'tmpdir'

def check(condition)
  raise "Failed at #{caller.first}" unless condition
end

def wait_for
  Timeout.timeout(5) { sleep 0.02 until yield }
end

def rejects(status)
  yield
  raise "Expected HTTP #{status} at #{caller.first}"
rescue FilmQueue::Error => e
  check(e.status == status)
end

# The test queue starts real, cancellable subprocesses. Substitute small Ruby
# fixtures for both Python entry points and the model download.
def fixtures(tmp)
  ENV['FILM_DATA'] = tmp
  ENV['FILM_EXPORT'] = File.join(tmp, 'exports')
  ENV['FILM_PYTHON'] = RbConfig.ruby
  Dir.mkdir(File.join(tmp, 'web'))
  %w[queue.rb storage.rb].each { |file| FileUtils.cp(File.expand_path("../#{file}", __dir__), tmp) }
  File.write(File.join(tmp, 'capabilities.py'), <<~'RUBY')
    abort unless ARGV == ['--json']
    puts '{"face_available":true,"modes":["fast"],"gpu":""}'
  RUBY
  File.write(File.join(tmp, 'render.py'), <<~'RUBY')
    require 'json'
    Dir.chdir(ARGV.fetch(0))
    job = JSON.parse(File.read('job.json'))
    abort if job['face'] && ENV['FILM_FACE_MODEL_ROOT'] != '/cache'
    case job['name']
    when 'slow'
      File.write('started', Process.pid.to_s)
      sleep 30
    when 'crash'
      exit 1
    end
    File.write('output.mp4', File.read('source'))
    File.write('job.new', JSON.generate(job.merge('status' => 'done')))
    File.rename('job.new', 'job.json')
  RUBY
  File.write(File.join(tmp, 'face_models.rb'), <<~'RUBY')
    module FaceModels
      class Error < StandardError; end
      def self.ready?
        File.exist?(File.join(__dir__, 'cached'))
      end
      def self.ensure!
        yield 'face_download'
        yield 'face_download:42'
        case ENV['TEST_MODEL']
        when 'stalled' then sleep 30
        when 'fail' then raise Error, 'face_integrity'
        end
        File.write(File.join(__dir__, 'cached'), '')
        '/cache'
      end
    end
  RUBY
  require File.join(tmp, 'queue')
  # CI may run tests in a small tmpfs. No actual video data is written.
  Storage.define_singleton_method(:free) { |_| Storage::RESERVE + 1024 }
end

Dir.mktmpdir('film-queue-') do |tmp|
  fixtures(tmp)
  q = FilmQueue.new
  begin
    begin
      FilmQueue.new
      raise 'Second queue started without an exclusive lease'
    rescue RuntimeError => e
      raise unless e.message.include?('Another worker')
    end

    options = { 'mode' => 'fast', 'face' => false, 'folder' => 'Cinéma 影片' }
    ENV['FILM_BUFFER_DIR'] = tmp
    body = File.join(tmp, '0000000001')
    File.write(body, 'video')
    upload = ->(name) { q.upload(name, options, body).fetch('id') }
    empty = File.join(tmp, '0000000002')
    File.write(empty, '')
    rejects(400) { q.upload('empty', options, empty) }
    rejects(400) { q.upload('wrong', options.merge('folder' => '../'), body) }
    rejects(400) { q.upload('outside', options, '/etc/passwd') }
    check(q.upload_bytes == 1024)
    rejects(404) { q.video('0' * 32) }
    rejects(404) { q.delete('..') }
    check(q.jobs.empty?)

    key = upload.call('movie.mp4')
    wait_for { q.jobs.first['status'] == 'done' }
    _, file = q.video(key)
    copy = q.reuse(key, options).fetch('id')
    check(File.identical?(File.join(Storage::JOBS, key, 'source'), File.join(Storage::JOBS, copy, 'source')))
    q.delete(key)
    check(file.read == 'video')
    file.close
    wait_for { q.jobs.first['status'] == 'done' }
    q.delete(copy)

    key = upload.call('slow')
    wait_for { File.exist?(File.join(Storage::JOBS, key, 'started')) }
    rejects(409) { q.video(key) }
    later = upload.call('later')
    q.delete(upload.call('discard'))
    Timeout.timeout(5) { q.delete(key) }
    wait_for { q.jobs.first['status'] == 'done' }
    q.delete(later)
    key = upload.call('crash')
    wait_for { q.jobs.first['status'] == 'error' }
    q.delete(key)

    options['face'] = true
    ENV['TEST_MODEL'] = 'fail'
    key = upload.call('portrait')
    wait_for { q.jobs.first['detail'] == 'face_integrity' }
    check(q.jobs.first['status'] == 'error')
    q.delete(key)
    ENV['TEST_MODEL'] = 'stalled'
    key = upload.call('portrait')
    wait_for { q.jobs.first['detail'] == 'face_download:42' }
    Timeout.timeout(5) { q.delete(key) }
    key = upload.call('portrait')
    wait_for { q.jobs.first['detail'] == 'face_download:42' }
    Timeout.timeout(5) { q.shutdown }
    ENV['TEST_MODEL'] = 'success'
    q = FilmQueue.new
    wait_for { q.jobs.first['status'] == 'done' }
    check(q.capabilities['face_ready'])
    q.delete(key)
    check(q.jobs.empty?)
  ensure
    q.shutdown
  end
end

puts 'PASS queue lease, upload, reuse, stream, cancellation, model errors and restart'
