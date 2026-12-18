#!/bin/sh
set -eu
cd "$(dirname "$0")"
umask 077
. ./scripts/ruby-env
exec ruby deploy.rb "$@"
