# frozen_string_literal: true

require_relative '../deploy'

module DeployTest
  extend self

  def assert(condition)
    raise "Failed at #{caller.first}" unless condition
  end

  def assert_equal(expected, actual)
    raise "Expected #{expected.inspect} at #{caller.first}, got #{actual.inspect}" unless expected == actual
  end

  def assert_raises(error)
    yield
    raise "Expected #{error} at #{caller.first}"
  rescue error
    nil
  end
  class Devices
    def initialize(*devices)
      @devices = devices
    end

    def chardev?(path) = @devices.include?(path)
    def file?(path) = path.start_with?('/usr/lib/wsl/lib/')
    def directory?(path) = path == '/usr/lib/wsl/drivers'
    def symlink?(_path) = false
    def stat(_path) = Struct.new(:gid).new(992)
  end

  def profile(devices, *args, env: {})
    opts = Deploy.options(['--docker', *args])
    [Deploy.docker_profile(opts, env, fs: devices), env]
  end

  def test_cpu
    assert_equal [[], {}], profile(Devices.new('/dev/dxg'))
    opts = Deploy.options(%w[--docker --faces --face-threads 4 --lan --port 7765])
    assert !opts.key?(:faces)
    assert_equal 4, opts[:face_threads]
    assert_equal 'auto', opts[:lan]
    assert_equal 7765, opts[:port]
  end

  def test_gpu_pv
    devices = Devices.new('/dev/dxg', '/dev/nvidiactl')
    both = profile(devices, '--gpu')
    assert_equal %w[-f compose.yaml -f compose.hyperv.yaml], both.first
    assert_equal({ 'FILM_VULKAN' => '1', 'FILM_REQUIRE_GPU' => 'both' }, both.last)
    assert_equal both, profile(devices, '--gpu', 'hyperv')
    assert_equal both, profile(devices, '--vulkan')
    assert_equal({ 'FILM_VULKAN' => '0', 'FILM_REQUIRE_GPU' => 'gl' }, profile(devices, '--gl').last)
  end

  def test_nvidia_and_dri
    node = '/dev/dri/renderD145'
    devices = Devices.new(node, '/dev/nvidiactl')
    assert_equal 'compose.nvidia.yaml', profile(devices, '--gpu').first.last
    files, env = profile(devices, '--gpu', 'dri', env: { 'FILM_RENDER_NODE' => node })
    assert_equal 'compose.dri.yaml', files.last
    assert_equal '992', env['FILM_RENDER_GID']
    assert_equal node, env['FILM_RENDER_NODE']
    assert_raises(ArgumentError) do
      profile(devices, '--gpu', 'dri', env: { 'FILM_RENDER_NODE' => '/dev/nvidiactl' })
    end
  end

  def test_invalid_configuration
    %w[auto nvidia dri hyperv].each do |target|
      assert_raises(ArgumentError) { profile(Devices.new, '--gpu', target) }
    end
    [%w[--gpu], %w[--docker --gl --gpu], %w[--face-threads -1], %w[--port 80]].each do |args|
      assert_raises(ArgumentError) { Deploy.options(args) }
    end
    assert_equal '127.0.0.1', Address.validate('127.0.0.1', false)
    assert_equal '192.168.1.50', Address.validate('192.168.1.50', true)
    assert_raises(ArgumentError) { Address.validate('192.168.1.50', false) }
    %w[127.0.0.1 0.0.0.0 8.8.8.8 ::1 10.0.0.1/8].each do |address|
      assert_raises(ArgumentError) { Address.validate(address, true) }
    end
  end

  def test_directory_layout
    Dir.mktmpdir do |dir|
      Dir.chdir(dir) do
        Dir.mkdir('web')
        File.symlink('web', 'alias')
        assert_raises(ArgumentError) { Deploy.storage_dirs(data: 'alias/files', output: 'exports') }
        assert !File.exist?('web/files')
        assert_raises(ArgumentError) { Deploy.storage_dirs(data: 'state', output: 'state/exports') }
        paths = Deploy.storage_dirs(data: 'state', output: 'video files')
        assert paths.all? { |path| File.directory?(path) }
      end
    end
  end
end

DeployTest.test_cpu
DeployTest.test_gpu_pv
DeployTest.test_nvidia_and_dri
DeployTest.test_invalid_configuration
DeployTest.test_directory_layout
puts 'Deployment tests passed'
