# frozen_string_literal: true

require 'fileutils'
require 'open3'
require 'optparse'
require 'securerandom'
require 'socket'
require 'tmpdir'
require_relative 'address'

module Deploy
  ROOT = __dir__
  RUNTIME = File.join(ROOT, '.runtime')

  module_function

  def options(argv)
    opts = { port: 0, data: 'film-data', output: 'exports', face_threads: ENV.fetch('FILM_FACE_THREADS', '0') }
    parser = OptionParser.new do |o|
      o.banner = 'Usage: ./deploy.sh [options]'
      o.on('--docker', 'Build and start Docker Compose in the background') { opts[:docker] = true }
      o.on('--lan [PRIVATE_IP]', 'Allow LAN access with HTTP Basic authentication') { |ip| opts[:lan] = ip || 'auto' }
      o.on('--port PORT', 'Host port, 0 picks an available port') { |v| opts[:port] = Integer(v, 10) }
      o.on('--data PATH', 'Private uploads and queue directory') { |v| opts[:data] = v }
      o.on('--output PATH', 'Restored MP4 directory') { |v| opts[:output] = v }
      o.on('--faces', 'Compatibility flag. Portrait models download on first use.') {}
      o.on('--face-threads COUNT', 'CPU thread limit for CodeFormer, 0 for automatic') { |v| opts[:face_threads] = v }
      o.on('--vsr', 'Install CPU RealBasicVSR and PyTorch') { opts[:vsr] = true }
      o.on('--gl', 'Install FSRCNNX for hardware OpenGL 4.3') { opts[:gl] = true }
      o.on('--vulkan', 'Build experimental Hyper-V Dozen and SRMD, includes --gl') { opts[:vulkan] = true }
      o.on('--gpu [PROFILE]', %w[auto hyperv dri nvidia], 'Enable Docker GPU compute (auto, hyperv, dri, nvidia)') do |v|
        opts[:gpu] = v || 'auto'
      end
      o.on('-h', '--help', 'Show this help') { puts o; exit }
    end
    parser.parse!(argv)
    raise ArgumentError, "Unexpected arguments: #{argv.join(' ')}" unless argv.empty?
    opts[:face_threads] = Integer(opts[:face_threads], 10)
    raise ArgumentError, '--face-threads must be zero or positive.' if opts[:face_threads].negative?
    unless opts[:port].zero? || opts[:port].between?(1024, 65_535)
      raise ArgumentError, 'Port must be 0 (random) or 1024–65535.'
    end
    if opts[:gpu] && !opts[:docker]
      raise ArgumentError, '--gpu selects Docker profiles. For native deployments use --gl or --vulkan.'
    end
    if opts[:docker] && opts.values_at(:gpu, :gl, :vulkan).compact.size > 1
      raise ArgumentError, 'Select one of --gpu, --gl or --vulkan for Docker.'
    end
    opts
  end

  def default_ip
    # UDP connect performs a route lookup without sending traffic.
    UDPSocket.open do |s|
      s.connect('192.0.2.1', 9)
      s.local_address.ip_address
    end
  end

  def credentials(folder)
    auth = File.join(folder, '.film-users')
    login = File.join(folder, 'login.txt')
    raise ArgumentError, 'Credential files cannot be symlinks.' if File.symlink?(auth) || File.symlink?(login)

    unless File.exist?(auth)
      token = SecureRandom.urlsafe_base64(18)
      hashed, status = Open3.capture2('openssl', 'passwd', '-6', '-stdin', stdin_data: token + "\n")
      raise 'Unable to generate LAN credentials.' unless status.success? && hashed.start_with?('$6$')

      File.open(login, 'wx', 0o600) { |f| f.puts "User: film\nPassword: #{token}" }
      File.open(auth, 'wx', 0o600) { |f| f.puts "film:#{hashed}" }
    end
    unless File.file?(auth) && File.size?(auth) && (File.stat(auth).mode & 0o077).zero?
      raise ArgumentError, 'Use a private non-empty .film-users file (mode 600).'
    end
    puts "LAN user: film. Local credentials: #{File.exist?(login) ? login : auth}"
    auth
  end

  def executable(name)
    ENV.fetch('PATH').split(File::PATH_SEPARATOR).each do |dir|
      path = File.expand_path(name, dir)
      return path if File.file?(path) && File.executable?(path)
    end
    nil
  end

  def nginx
    binary = executable('nginx') || '/usr/sbin/nginx'
    return binary if File.executable?(binary)

    prefix = File.join(RUNTIME, 'nginx')
    local = File.join(prefix, 'usr/sbin/nginx')
    unless File.executable?(local)
      raise 'Install nginx or use --docker.' unless executable('apt-get')

      Dir.mktmpdir do |stage|
        system('apt-get', 'download', 'nginx', chdir: stage, exception: true)
        Dir.glob(File.join(stage, '*.deb')).each { |pkg| system('dpkg-deb', '-x', pkg, prefix, exception: true) }
      end
    end
    raise 'Please install the nginx package for your distribution.' unless File.executable?(local)

    local
  end

  def install(opts, env)
    python = File.join(ROOT, '.venv/bin/python')
    uv = executable('uv') || File.join(RUNTIME, 'bootstrap/bin/uv')
    unless File.executable?(uv)
      system('python3', '-m', 'venv', File.join(RUNTIME, 'bootstrap'), exception: true)
      system(File.join(RUNTIME, 'bootstrap/bin/python'), '-m', 'pip', 'install', 'uv==0.12.19', exception: true)
    end
    env['PATH'] = "#{File.dirname(uv)}:#{ENV.fetch('PATH')}"
    system(uv, 'venv', '--python', '3.12', '.venv', exception: true) unless File.executable?(python)
    deps = ['-r', 'requirements.txt']
    deps.push('-r', 'requirements-vsr.txt') if opts[:vsr]
    system(uv, 'pip', 'install', '--python', python, *deps, exception: true)
    extra = []
    extra << '--vsr' if opts[:vsr]
    extra << '--gl' if opts[:gl] || opts[:vulkan]
    system(python, 'scripts/setup-models.py', *extra, exception: true) unless extra.empty?
    if opts[:vulkan] && !(File.executable?('ncnn/srmd') && File.executable?('gpu/probe'))
      system(env, 'bash', 'gpu/setup.sh', exception: true)
    end
    env['FILM_NGINX'] = nginx
    env['FILM_PYTHON'] = python
  end

  def docker_profile(opts, env, fs: File)
    target = opts[:vulkan] ? 'hyperv' : opts[:gpu] || (opts[:gl] && 'auto')
    return [] unless target

    if target == 'auto'
      target = if fs.chardev?('/dev/dxg')
                 'hyperv'
               elsif fs.chardev?('/dev/nvidiactl')
                 'nvidia'
               else
                 'dri'
               end
    end
    case target
    when 'hyperv'
      required = %w[libdxcore.so libd3d12.so libd3d12core.so]
      unless fs.chardev?('/dev/dxg') && fs.directory?('/usr/lib/wsl/drivers') &&
             required.all? { |file| fs.file?("/usr/lib/wsl/lib/#{file}") }
        raise ArgumentError, 'GPU-PV requires /dev/dxg, D3D12, DXCore and guest drivers. See gpu/README.md.'
      end
      env['FILM_VULKAN'] = opts[:gl] ? '0' : '1'
      env['FILM_REQUIRE_GPU'] = opts[:gl] ? 'gl' : 'both'
    when 'dri'
      node = env.fetch('FILM_RENDER_NODE', '')
      node = Dir.glob('/dev/dri/renderD[0-9]*').first if node.empty?
      unless node&.match?(%r{\A/dev/dri/renderD[0-9]+\z}) && !fs.symlink?(node) && fs.chardev?(node)
        raise ArgumentError, 'No DRM render device. Set FILM_RENDER_NODE=/dev/dri/renderDNNN or omit --gpu.'
      end
      env['FILM_RENDER_NODE'] = node
      env['FILM_RENDER_GID'] = fs.stat(node).gid.to_s
    when 'nvidia'
      raise ArgumentError, 'NVIDIA driver missing. Check /dev/nvidiactl and NVIDIA Container Toolkit.' unless fs.chardev?('/dev/nvidiactl')
    else
      raise ArgumentError, 'Unsupported GPU profile.'
    end
    puts "Docker GPU profile: #{target}"
    ['-f', 'compose.yaml', '-f', "compose.#{target}.yaml"]
  end

  # Resolve existing symlinks before creating missing directories.
  def destination(path)
    parent = File.expand_path(path)
    tail = []
    until File.exist?(parent)
      tail.unshift(File.basename(parent))
      parent = File.dirname(parent)
    end
    File.join(File.realpath(parent), *tail)
  end

  def storage_dirs(opts)
    web = File.realpath('web')
    data, output = opts.values_at(:data, :output).map { |path| destination(path) }
    if [data, output].any? { |dir| dir == web || dir.start_with?(web + '/') }
      raise ArgumentError, 'Keep application data outside the web directory.'
    end
    if data == output || data.start_with?(File.join(output, '/')) || output.start_with?(File.join(data, '/'))
      raise ArgumentError, 'Use separate, non-nested data and output directories.'
    end
    FileUtils.mkdir_p([data, output], mode: 0o700)
    [data, output]
  end

  def main(argv)
    File.umask(0o077)
    Dir.chdir(ROOT)
    opts = options(argv)
    if opts[:docker] && Process.uid.zero?
      raise ArgumentError, 'Run the launcher as the unprivileged user who owns the data directories.'
    end
    lan = !!opts[:lan]
    host = Address.validate(opts[:lan] == 'auto' ? default_ip : opts[:lan] || '127.0.0.1', lan)
    data, output = storage_dirs(opts)
    env = {
      'FILM_HOST' => host, 'FILM_DATA' => data, 'FILM_EXPORT' => output, 'FILM_STORAGE_LABEL' => output,
      'FILM_LAN' => lan ? '1' : '0', 'FILM_CONTAINER' => '0',
      'FILM_UID' => Process.uid.to_s, 'FILM_GID' => Process.gid.to_s, 'FILM_VSR' => opts[:vsr] ? '1' : '0',
      'FILM_FACE_THREADS' => opts[:face_threads].to_s,
      'OMP_NUM_THREADS' => '6', 'OMP_WAIT_POLICY' => 'PASSIVE', 'OPENBLAS_NUM_THREADS' => '1', 'MKL_NUM_THREADS' => '6'
    }
    env['FILM_RENDER_NODE'] = ENV['FILM_RENDER_NODE'] if ENV.key?('FILM_RENDER_NODE')
    profile = docker_profile(opts, env) if opts[:docker]
    env['FILM_AUTH_FILE'] = credentials(data) if lan
    FileUtils.mkdir_p(RUNTIME, mode: 0o700)
    if opts[:docker]
      system('docker', 'compose', 'version', exception: true)
    else
      install(opts, env)
    end
    port = TCPServer.open(host, opts[:port]) { |s| s.local_address.ip_port }
    env['FILM_PORT'] = env['FILM_PUBLIC_PORT'] = port.to_s
    if opts[:docker]
      system(env, 'docker', 'compose', *profile, 'up', '-d', '--build', '--wait', '--wait-timeout', '210', exception: true)
    end
    puts "Film Lab   http://#{host}:#{port}/\nMP4        #{output}"
    $stdout.flush
    exec(env, 'ruby', 'gateway.rb') unless opts[:docker]
  end
end

if $PROGRAM_NAME == __FILE__
  begin
    Deploy.main(ARGV)
  rescue ArgumentError, OptionParser::ParseError, SystemCallError, RuntimeError => e
    abort e.message
  end
end
