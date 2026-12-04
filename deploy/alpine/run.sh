#!/bin/sh
# What the OpenRC service runs (as user mcp-sofabaton). Loads the environment
# file, then replaces itself with the server, so supervise-daemon watches the
# server process itself. Every Sofabaton setting is an environment variable, so
# give it a subcommand to run that with exactly the service's settings:
#   su -s /bin/sh mcp-sofabaton -c '/opt/mcp-server-sofabaton/run.sh doctor'
#   su -s /bin/sh mcp-sofabaton -c '/opt/mcp-server-sofabaton/run.sh call get_status'
# With no arguments it does what the service does: serve --http.
set -eu
ENV_FILE="${MCP_SOFABATON_ENV:-/etc/mcp-server-sofabaton/env}"
if [ -r "$ENV_FILE" ]; then
	set -a  # export every variable the file sets
	# shellcheck disable=SC1090
	. "$ENV_FILE"
	set +a
fi
export SOFABATON_STATE_DIR="${SOFABATON_STATE_DIR:-/var/lib/mcp-server-sofabaton}"
# The venv beside this script: /opt/mcp-server-sofabaton/venv after install.sh, or the release's own
# under ha-deploy's release mode, where this is /opt/mcp-server-sofabaton/current/run.sh (a link
# to the running release, hence readlink). `python -m`, not the venv's mcp-server-sofabaton script:
# that script names the interpreter by the path the venv was built at, and a release is built in
# one place and run from another.
here=$(dirname "$(readlink -f "$0")")
if [ "$#" -gt 0 ]; then
	exec "$here/venv/bin/python" -m sofabaton_mcp "$@"
fi
# MCP_SERVE_ARGS is split into words on purpose (e.g. "--dry-run --no-redact")
# shellcheck disable=SC2086
exec "$here/venv/bin/python" -m sofabaton_mcp serve --http ${MCP_SERVE_ARGS:-}
