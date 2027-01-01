#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="/opt/synapsMEDIA"
STATE_DIR="/var/lib/synaps-media"

mkdir -p "$STATE_DIR"/{tmp,clips,exports,waveforms,logs}

if [ ! -f "$REPO_DIR/.env" ]; then
    cp "$REPO_DIR/.env.example" "$REPO_DIR/.env"
    echo "Bitte Secrets in $REPO_DIR/.env setzen."
fi

if [ ! -d "$REPO_DIR/.venv" ]; then
    python3 -m venv "$REPO_DIR/.venv"
    "$REPO_DIR/.venv/bin/pip" install --upgrade pip
    "$REPO_DIR/.venv/bin/pip" install -r "$REPO_DIR/requirements.txt"
fi

cp "$REPO_DIR/deploy/synapsmedia.service" /etc/systemd/system/
cp "$REPO_DIR/deploy/synapsmedia-clip-worker.service" /etc/systemd/system/
systemctl daemon-reload

echo "Bootstrap fertig. Schema anwenden mit:"
echo "  psql -U postgres -d synaps_brain -f $REPO_DIR/sql/001_init_synaps_media.sql"
