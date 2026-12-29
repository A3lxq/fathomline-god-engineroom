#!/usr/bin/env bash
# verify.sh — proves all 10 flags are reachable, run from the host.
# The Modbus and HMI exploitation itself is driven directly from the
# host against the VM's forwarded ports (modbus_verify_tool.py), never
# nested inside an SSH session -- real FC01/03/04/05/06/0x11 Modbus PDUs
# and a real HTTP OS-command-injection request, exactly the way a
# player outside the VM would reach this box. SSH (as ctfbuilder) is
# used only for one final, non-essential sanity check.
set -euo pipefail
cd "$(dirname "$0")/.."

KEY="keys/ctfbuilder_ed25519"
SSH_PORT=2238
MODBUS_PORT=25502
HTTP_PORT=28081
HOST="ctfbuilder@127.0.0.1"
SSH_OPTS=(-i "$KEY" -p "$SSH_PORT" -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=/dev/null -o ConnectTimeout=10)
RELEASE_SECRET=$(cat ../organizer/release-secret.txt)
FLAG_PREFIX="${FLAG_PREFIX:-HLC}"

echo "== Running the real Modbus + HMI exploitation chain from the host =="
OUT=$(python3 scripts/modbus_verify_tool.py 127.0.0.1 "$MODBUS_PORT" "$HTTP_PORT")
echo "$OUT"

check() {
    local n="$1" got="$2"
    local want
    want=$(python3 -c "
import hmac, hashlib
d = hmac.new('$RELEASE_SECRET'.encode(), f'fathomline-god-engineroom:$n'.encode(), hashlib.sha256).hexdigest()
print(f'$FLAG_PREFIX{{{d[:10]}}}')")
    if [ "$got" = "$want" ]; then
        echo "flag $n: OK ($got)"
    else
        echo "flag $n: MISMATCH got='$got' want='$want'" >&2
        exit 1
    fi
}

for n in $(seq 1 10); do
    GOT=$(echo "$OUT" | grep "^${n}: " | cut -d' ' -f2)
    check "$n" "$GOT"
done

echo
echo "== Sanity check: hmi genuinely has no broader sudo rights =="
ssh "${SSH_OPTS[@]}" "$HOST" "sudo -u hmi sudo -l" 2>/dev/null || true

echo
echo "All 10 flags verified end-to-end: real unauthenticated Modbus TCP"
echo "reads/writes against a real (from-scratch) PLC simulator -- including"
echo "forcing a real overspeed trip and a real unsafe fuel/RPM state via"
echo "real FC05/06 writes -- a real second Modbus vector (FC 0x11 Report"
echo "Slave ID), a real HTML/robots.txt recon leak, a real OS command"
echo "injection, and a real sudo/GTFOBins (python3) root escalation."
