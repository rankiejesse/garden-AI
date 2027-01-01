#!/bin/sh
# The caller supplies a staged, public package tree and its copied smoke script.
set -eu
if [ "$#" -ne 2 ]; then
  echo "Usage: run-release-check-systemd.sh STAGED_DIRECTORY PYTHON" >&2
  exit 2
fi
case "$1" in
  /*) ;;
  *) exit 2 ;;
esac
test -f "$1/check-mcp-release.py"
candidate=$1
python=$2
set -- --wait --pipe --collect --quiet --property=DynamicUser=yes
set -- "$@" --property=PrivateNetwork=yes --property=PrivateTmp=yes --property=ProtectHome=yes
set -- "$@" --property=ProtectSystem=strict --property=NoNewPrivileges=yes --property=UMask=0077
set -- "$@" --property='InaccessiblePaths=/var/lib/private/garden-ai /var/backups -/etc/garden-ai -/etc/garden-push-relay.env'
set -- "$@" --setenv="PYTHONPATH=$candidate" --setenv=FLOWER_GARDEN_RUN_PROFILE=automated-test
exec systemd-run "$@" "$python" -m flower_garden.credential_logging "$python" "$candidate/check-mcp-release.py"
