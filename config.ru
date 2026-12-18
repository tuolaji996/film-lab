# frozen_string_literal: true

require_relative 'queue'
require_relative 'server'

queue = FilmQueue.new
at_exit { queue.shutdown }
run FilmApp.new(queue)
