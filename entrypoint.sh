#!/bin/sh
# Run as whoever owns ./output on the host, so generated files belong to that user.
# (If that owner is root, e.g. rootless Docker, this stays root, which is correct there.)
set -e
exec setpriv --reuid="$(stat -c %u /app/output)" --regid="$(stat -c %g /app/output)" --clear-groups python "$@"
