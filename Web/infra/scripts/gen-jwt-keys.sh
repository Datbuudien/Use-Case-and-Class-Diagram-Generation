#!/usr/bin/env bash
# Generate the RS256 key pair used by the auth service to sign JWTs (local development only).
# Output: infra/secrets/jwt-private.pem (PKCS#8) and infra/secrets/jwt-public.pem. Existing keys are kept.
set -euo pipefail

secrets_dir="$(cd "$(dirname "$0")/.." && pwd)/secrets"
private_key="$secrets_dir/jwt-private.pem"
public_key="$secrets_dir/jwt-public.pem"

mkdir -p "$secrets_dir"
if [[ -f "$private_key" ]]; then
  echo "JWT keys already exist in $secrets_dir — delete them first to rotate."
  exit 0
fi

openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out "$private_key"
openssl pkey -in "$private_key" -pubout -out "$public_key"
# Readable by the auth container, which runs as uid 1001 and sees the files through a bind mount with these modes
# (see infra/scripts/ensure-env.mjs). A local development key only.
chmod 755 "$secrets_dir" 2>/dev/null || true
chmod 644 "$private_key" "$public_key" 2>/dev/null || true
echo "Generated $private_key and $public_key"
