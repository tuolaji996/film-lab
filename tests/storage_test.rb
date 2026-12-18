# frozen_string_literal: true

require 'tmpdir'

def check(condition)
  raise "Failed at #{caller.first}" unless condition
end

def rejects(*errors)
  yield
  raise "Expected rejection at #{caller.first}"
rescue *errors
  nil
end

Dir.mktmpdir('film-storage-') do |tmp|
  ENV['FILM_DATA'] = File.join(tmp, 'data')
  ENV['FILM_EXPORT'] = File.join(tmp, 'exports')
  require_relative '../storage'
  Storage.setup
  check(File.directory?(Storage::JOBS))
  check(Storage.free(Storage::JOBS).positive?)
  check(Storage.label("  Cafe\u0301 影像  ") == 'Café 影像')
  ['..', '../outside', '/root', "a\nb", "a\0", 'x' * 65, '𠀀' * 64].each do |folder|
    rejects(ArgumentError) { Storage.label(folder) }
  end

  folder = 'Cinéma 測試'
  dest = File.join(Storage::EXPORT, folder)
  outside = File.join(tmp, 'outside')
  Dir.mkdir(outside)
  Storage.directory(folder, create: true) do |pinned|
    check(Storage.free(pinned).positive?)
    File.rename(dest, dest + '-old')
    File.symlink(outside, dest)
    File.write(File.join(pinned, 'pinned'), 'test')
    check(!File.exist?(File.join(outside, 'pinned')))
    check(File.file?(File.join(dest + '-old', 'pinned')))
  end
  rejects(Errno::ELOOP, Errno::ENOTDIR) { Storage.validate_folder(folder) }
  File.unlink(dest)
  File.rename(dest + '-old', dest)

  id = 'ab' * 16
  path = File.join(Storage::JOBS, id)
  Dir.mkdir(path)
  job = { 'id' => id, 'name' => 'Été++_影像.1.mp4', 'folder' => folder }
  name = Storage.filename(path, job)
  check(name == "Été__影像_1-#{id}.mp4")
  rejects(ArgumentError) { Storage.filename(path, job.merge('id' => '..')) }
  target = File.join(dest, name)
  marker = File.join(path, 'export.json')
  record = lambda do |fields|
    stat = File.stat(target)
    receipt = [stat.dev, stat.ino, stat.size, (stat.mtime.to_r * 10**9).to_i]
    File.write(marker, JSON.generate(receipt.take(fields)))
  end

  File.write(target, 'video')
  record.call(4)
  stream = Storage.open_video(path, job)
  File.rename(target, target + '-old')
  File.write(target, 'other')
  check(stream.read == 'video')
  stream.close
  rejects(Errno::ENOENT) { Storage.open_video(path, job) }
  Storage.discard(path, job)
  check(File.read(target) == 'other')
  check(!File.exist?(marker))

  record.call(4)
  File.write(target, 'replaced in place')
  rejects(Errno::ENOENT) { Storage.open_video(path, job) }
  Storage.discard(path, job)
  check(File.exist?(target))

  record.call(2)
  rejects(Errno::ENOENT) { Storage.open_video(path, job) }
  Storage.discard(path, job)
  check(!File.exist?(target))

  File.symlink(target + '-old', target)
  record.call(4)
  rejects(Errno::ELOOP) { Storage.open_video(path, job) }
  Storage.discard(path, job)
  check(File.symlink?(target))
  File.unlink(target)

  File.write(target, 'complete')
  record.call(4)
  Storage.discard(path, job)
  check(!File.exist?(target) && !File.exist?(marker))

  legacy = File.join(path, 'output.mp4')
  File.write(legacy, 'legacy')
  stream = Storage.open_video(path, job)
  check(stream.read == 'legacy')
  stream.close
  File.unlink(legacy)
  File.mkfifo(legacy)
  rejects(Errno::ENOENT) { Storage.open_video(path, job) }
end

puts 'PASS export identity, folder confinement and legacy downloads'
