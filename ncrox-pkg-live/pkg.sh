#!/system/bin/sh
# Executed by Bash as $PREFIX/bin/pkg. No eval, PATH sourcing, or privilege escalation.
set -eu
: "${PREFIX:?pkg: PREFIX is not configured}"
exec "$PREFIX/libexec/satanachia-pkg" "$@"
