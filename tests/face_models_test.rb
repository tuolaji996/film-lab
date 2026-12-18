# frozen_string_literal: true

require 'minitest/autorun'
require 'tmpdir'
require 'io/wait'
require_relative '../face_models'

class FaceModelsTest < Minitest::Test
  def setup
    @tmp = Dir.mktmpdir
    @old_data, @old_root = ENV.values_at('FILM_DATA', 'FILM_MODEL_ROOT')
    ENV['FILM_DATA'] = File.join(@tmp, 'data')
    ENV.delete('FILM_MODEL_ROOT')
    @cache = File.join(ENV['FILM_DATA'], 'models')
    @original_assets = FaceModels.send(:remove_const, :ASSETS)
    @assets = @original_assets.map do |name, _, _, _|
      [name, name.bytesize, Digest::SHA256.hexdigest(name), "https://example.invalid/#{name}"]
    end
    FaceModels.const_set(:ASSETS, @assets)
    @calls = []
    @fake = lambda do |uri, _, &receive|
      bytes = File.basename(uri.path)
      @calls << bytes
      bytes.each_char { |ch| receive.call(ch) }
    end
  end

  def teardown
    FaceModels.send(:remove_const, :ASSETS)
    FaceModels.const_set(:ASSETS, @original_assets)
    ENV['FILM_DATA'], ENV['FILM_MODEL_ROOT'] = @old_data, @old_root
    FileUtils.remove_entry(@tmp)
  end

  def install(&block)
    FaceModels.stub(:stream, @fake) do
      FaceModels.stub(:available, FaceModels::RESERVE + 1000) { FaceModels.ensure!(&block) }
    end
  end

  def test_cache_progress_and_revalidation
    updates = []
    refute FaceModels.ready?
    assert_equal @cache, install { |s| updates << s }
    assert_equal 'face_download', updates.shift
    assert_equal 'face_download:100', updates.last
    percentages = updates.map { |s| Integer(s.split(':').last) }
    assert_equal percentages.sort.uniq, percentages
    assert FaceModels.ready?
    assert_equal @cache, install { flunk 'Unnecessary fetch' }
    assert_equal @assets.size, @calls.size
    name = @assets.last.first
    File.write(File.join(@cache, name), name.reverse)
    refute FaceModels.ready?
    install
    assert_equal @assets.size + 1, @calls.size
    assert_equal name, @calls.last
  end

  def test_legacy_read_only_root
    ENV['FILM_MODEL_ROOT'] = @tmp
    @assets.each { |name, *| File.write(File.join(@tmp, name), name) }
    assert_equal @tmp, install
    assert_empty @calls
    refute File.exist?(@cache)
  end

  def test_reject_overflow_truncation_and_wrong_checksum
    name = @assets.first.first
    [name + 'x', name.chop, name.reverse].each do |bad|
      @fake = ->(*, &receive) { receive.call(bad) }
      assert_equal 'face_integrity', assert_raises(FaceModels::Error) { install }.message
      refute File.exist?(File.join(@cache, name))
      assert_empty Dir.glob(File.join(@cache, '.*.part'))
    end
  end

  def test_low_disk_space
    FaceModels.stub(:available, FaceModels::RESERVE) do
      assert_equal 'face_space', assert_raises(FaceModels::Error) { FaceModels.ensure! }.message
    end
  end

  def test_symlink_rejection
    File.symlink(@tmp, ENV['FILM_DATA'])
    assert_equal 'face_integrity', assert_raises(FaceModels::Error) { install }.message
    File.unlink(ENV['FILM_DATA'])
    FileUtils.mkdir_p(@cache)
    trap = File.join(@tmp, 'original')
    File.write(trap, 'keep')
    File.symlink(trap, File.join(@cache, @assets.first.first))
    assert_equal 'face_integrity', assert_raises(FaceModels::Error) { install }.message
    assert_equal 'keep', File.read(trap)
  end

  def test_parallel_writers_and_crash_recovery
    FileUtils.mkdir_p(@cache)
    stale = File.join(@cache, '.face-download-abandoned.part')
    File.write(stale, 'stale')
    FaceModels.stub(:available, FaceModels::RESERVE + 1000) do
      FaceModels.stub(:stream, @fake) do
        workers = Array.new(4) { Thread.new { FaceModels.ensure! } }
        assert_equal [@cache] * 4, workers.map(&:value)
      end
    end
    refute File.exist?(stale)
    assert_equal @assets.size, @calls.size
  end

  def test_transient_network_failure_restarts_from_zero
    attempts = 0
    normal = @fake
    @fake = lambda do |uri, size, &receive|
      attempts += 1
      if attempts == 1
        receive.call('partial')
        raise Net::ReadTimeout
      end
      normal.call(uri, size, &receive)
    end
    FaceModels.stub(:sleep, nil) { install }
    assert_equal @assets.size + 1, attempts
    assert FaceModels.ready?
    assert_empty Dir.glob(File.join(@cache, '.*.part'))
  end

  def test_dead_writer_leaves_no_permanent_lock
    reader, writer = IO.pipe
    pid = fork do
      reader.close
      @fake = lambda do |_, _, &receive|
        receive.call('partial')
        writer.write('x')
        sleep 10
      end
      install
      exit! 1
    end
    writer.close
    begin
      assert reader.wait_readable(3)
      assert_equal 'x', reader.read(1)
    ensure
      Process.kill('KILL', pid)
      Process.wait(pid)
      reader.close
    end
    refute_empty Dir.glob(File.join(@cache, '.*.part'))
    assert_equal @cache, install
    assert_empty Dir.glob(File.join(@cache, '.*.part'))
    assert FaceModels.ready?
  end

  def test_insecure_redirect_rejected_before_http_request
    uri = URI('http://example.invalid/model')
    err = assert_raises(FaceModels::Error) { FaceModels.send(:stream, uri, 32) }
    assert_equal 'face_download_failed', err.message
  end
end
