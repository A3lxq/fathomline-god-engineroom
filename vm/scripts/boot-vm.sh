#!/usr/bin/env bash
# boot-vm.sh — starts this box's VM in the background, host-only
# networking (QEMU user-mode NAT). SSH (build/provisioning), the real
# Modbus TCP port, and the real HMI HTTP port are all forwarded to the
# host so verify.sh can drive the Modbus/HTTP exploitation directly
# from the host, without nesting it inside an SSH session.
set -euo pipefail
cd "$(dirname "$0")/.."

DISK="disks/fathomline-engineroom.qcow2"
SEED="seed/seed.img"
PIDFILE="disks/vm.pid"
MONITOR="disks/monitor.sock"
LOG="logs/vm-console.log"
SSH_PORT=2238
MODBUS_PORT=25502
HTTP_PORT=28081

if [ ! -f "$DISK" ] || [ ! -f "$SEED" ]; then
  echo "Missing $DISK or $SEED. Run ./scripts/create-disk.sh first." >&2
  exit 1
fi

if [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
  echo "VM already running (pid $(cat "$PIDFILE"))." >&2
  exit 1
fi

mkdir -p logs

ACCEL="tcg"
if [ -e /dev/kvm ] && sg kvm -c 'test -r /dev/kvm -a -w /dev/kvm' 2>/dev/null; then
  ACCEL="kvm"
fi
echo "Using acceleration: $ACCEL"

BOOT_CMD=(qemu-system-x86_64
  -name fathomline-engineroom
  -machine type=q35,accel=$ACCEL
  -cpu max
  -m 4096
  -smp 2
  -drive file="$DISK",if=virtio,format=qcow2,discard=unmap,detect-zeroes=unmap
  -drive file="$SEED",if=virtio,format=raw
  -netdev user,id=net0,hostfwd=tcp:127.0.0.1:$SSH_PORT-:22,hostfwd=tcp:127.0.0.1:$MODBUS_PORT-:502,hostfwd=tcp:127.0.0.1:$HTTP_PORT-:8080
  -device virtio-net-pci,netdev=net0
  -display none
  -serial file:"$LOG"
  -monitor unix:"$MONITOR",server,nowait
  -pidfile "$PIDFILE"
  -daemonize
)

if [ "$ACCEL" = "kvm" ]; then
  sg kvm -c "$(printf '%q ' "${BOOT_CMD[@]}")"
else
  "${BOOT_CMD[@]}"
fi

echo "VM starting (pid $(cat "$PIDFILE"))."
echo "Console log: vm/$LOG"
echo "SSH (build/provisioning only): ssh -i keys/ctfbuilder_ed25519 -p $SSH_PORT ctfbuilder@127.0.0.1"
echo "Modbus TCP (real, no auth): 127.0.0.1:$MODBUS_PORT"
echo "HMI HTTP: http://127.0.0.1:$HTTP_PORT/"
echo "Stop with: ./scripts/stop-vm.sh"
