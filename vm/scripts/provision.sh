#!/usr/bin/env bash
# provision.sh — runs ON THE HOST. Copies remote-provision.sh (plus the
# shared flag generator and the box's own Modbus/HMI code) into the VM
# and runs it there.
set -euo pipefail
cd "$(dirname "$0")/.."

KEY="keys/ctfbuilder_ed25519"
PORT=2238
HOST="ctfbuilder@127.0.0.1"
SSH_OPTS=(-i "$KEY" -p "$PORT" -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=/dev/null -o ConnectTimeout=10)

echo "== Waiting for SSH =="
for i in $(seq 1 60); do
  if ssh "${SSH_OPTS[@]}" "$HOST" 'echo ok' >/dev/null 2>&1; then
    echo "SSH is up."
    break
  fi
  sleep 5
  [ "$i" -eq 60 ] && { echo "VM never came up over SSH after 5 minutes." >&2; exit 1; }
done

echo "== Waiting for cloud-init to fully finish =="
set +e
ssh "${SSH_OPTS[@]}" "$HOST" 'sudo cloud-init status --wait'
CI_STATUS=$?
set -e
# cloud-init can exit 2 ("degraded done") on a transient apt-mirror
# hiccup -- tolerated here because remote-provision.sh below re-runs
# its own apt-independent setup and the packages it truly needs were
# already baked into user-data's own package list.
if [ "$CI_STATUS" -ne 0 ] && [ "$CI_STATUS" -ne 2 ]; then
  echo "cloud-init status --wait failed with exit $CI_STATUS" >&2
  exit 1
fi

RELEASE_SECRET=$(cat ../organizer/release-secret.txt)

echo "== Running remote-provision.sh =="
scp -i "$KEY" -P "$PORT" -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=/dev/null \
  scripts/remote-provision.sh ../flags/generate_flags.py \
  ../docker/modbus_engineroom.py ../docker/hmi_app.py "$HOST:/tmp/"
# RELEASE_SECRET is passed over the SSH session's environment only --
# never written into remote-provision.sh itself (that file is public).
ssh "${SSH_OPTS[@]}" "$HOST" "RELEASE_SECRET='$RELEASE_SECRET' bash /tmp/remote-provision.sh"

echo "Done. Next: ./scripts/verify.sh"
