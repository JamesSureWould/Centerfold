#!/usr/bin/env bash
set -euo pipefail

PUID="${PUID:-1000}"
PGID="${PGID:-1000}"
CONFIG_DIR="${CONFIG_DIR:-/config}"
MEDIA_DIR="${MEDIA_DIR:-/media}"

if ! [[ "${PUID}" =~ ^[0-9]+$ ]] || ! [[ "${PGID}" =~ ^[0-9]+$ ]]; then
  echo "[centerfold] ERROR: PUID and PGID must be positive integers (got PUID=${PUID}, PGID=${PGID})." >&2
  exit 1
fi

# Ensure newly downloaded and moved files retain group-friendly host permissions
umask 0002

if [ "$(id -u)" -eq 0 ]; then
  # Resolve or create target group matching PGID
  if ! getent group "${PGID}" >/dev/null 2>&1; then
    groupadd -g "${PGID}" centerfold
  fi
  TARGET_GROUP="$(getent group "${PGID}" | cut -d: -f1)"

  # Resolve or create target user matching PUID
  if ! getent passwd "${PUID}" >/dev/null 2>&1; then
    useradd -u "${PUID}" -g "${TARGET_GROUP}" -M -s /usr/sbin/nologin centerfold
  fi

  # Bootstrap persistent /config state subdirectories (never mixed into /media)
  mkdir -p \
    "${CONFIG_DIR}/cache/thumbnails" \
    "${CONFIG_DIR}/cache/previews" \
    "${CONFIG_DIR}/logs"

  # Bootstrap strict top-level /media layout without recursive chown over existing libraries
  mkdir -p \
    "${MEDIA_DIR}/People" \
    "${MEDIA_DIR}/Artists" \
    "${MEDIA_DIR}/_Unsorted" \
    "${MEDIA_DIR}/_Inbox"

  chown -R "${PUID}:${PGID}" "${CONFIG_DIR}"
  chown "${PUID}:${PGID}" \
    "${MEDIA_DIR}" \
    "${MEDIA_DIR}/People" \
    "${MEDIA_DIR}/Artists" \
    "${MEDIA_DIR}/_Unsorted" \
    "${MEDIA_DIR}/_Inbox" 2>/dev/null || true

  echo "[centerfold] Starting as UID=${PUID} GID=${PGID} (CONFIG_DIR=${CONFIG_DIR}, MEDIA_DIR=${MEDIA_DIR})"
  exec gosu "${PUID}:${PGID}" "$@"
else
  mkdir -p \
    "${CONFIG_DIR}/cache/thumbnails" \
    "${CONFIG_DIR}/cache/previews" \
    "${CONFIG_DIR}/logs" \
    "${MEDIA_DIR}/People" \
    "${MEDIA_DIR}/Artists" \
    "${MEDIA_DIR}/_Unsorted" \
    "${MEDIA_DIR}/_Inbox"
  exec "$@"
fi
