#!/usr/bin/env bash
# remote-provision.sh — runs INSIDE the guest (invoked by provision.sh
# over SSH as ctfbuilder, with sudo). Native build: the box's own real
# from-scratch Modbus TCP PLC simulator and real Flask HMI app, run as
# systemd services -- same code, same misconfigurations as the Docker
# build. Idempotent.
#
# Flags are STATIC (same convention as every other box's VM on this
# platform): derived once from a fixed release secret at provisioning
# time, baked into this image -- not per-deployment-secret like the
# Docker build. Reuses the box's own real flags/generate_flags.py,
# docker/modbus_engineroom.py and docker/hmi_app.py verbatim (scp'd in
# by provision.sh), so there's exactly one place each piece of logic
# lives.
set -euo pipefail

: "${RELEASE_SECRET:?RELEASE_SECRET must be passed in (never hardcode it here -- this script is public)}"
export CTF_SECRET="$RELEASE_SECRET"

flag() { python3 /tmp/generate_flags.py "$1"; }

echo "[*] Initializing Fathomline Engine Room (Modbus PLC + HMI panel)..."

echo "== hmi OS account: the Flask HMI's own run-as user, and the RCE/privesc target =="
sudo id -u hmi >/dev/null 2>&1 || sudo useradd -m -s /bin/bash hmi

flag 8 | sudo tee /home/hmi/user.txt >/dev/null
sudo tee /home/hmi/notes.txt >/dev/null <<EOF
Shift handover notes:
- Diagnostics console at /maintenance only pings -- keep it that way.
- IT gave this account passwordless sudo on python3 years ago for a
  one-off asset-inventory script. Never narrowed it. File a ticket (again).

Flag 9: $(flag 9)
EOF
sudo chown hmi:hmi /home/hmi/user.txt /home/hmi/notes.txt
sudo chmod 600 /home/hmi/user.txt
sudo chmod 644 /home/hmi/notes.txt

PYTHON3_PATH="$(command -v python3)"
sudo tee /etc/sudoers.d/hmi >/dev/null <<EOF
hmi ALL=(ALL) NOPASSWD: ${PYTHON3_PATH}
EOF
sudo chmod 440 /etc/sudoers.d/hmi
sudo visudo -c

flag 10 | sudo tee /root/root.txt >/dev/null
sudo chmod 600 /root/root.txt

echo "== Installing the Modbus engine-room PLC + HMI app code =="
sudo mkdir -p /opt/app
sudo cp /tmp/modbus_engineroom.py /opt/app/modbus_engineroom.py
sudo cp /tmp/hmi_app.py /opt/app/hmi_app.py
sudo cp /tmp/generate_flags.py /opt/app/generate_flags.py
sudo chmod a+rX /opt/app/modbus_engineroom.py /opt/app/hmi_app.py /opt/app/generate_flags.py

echo "== Installing the Modbus PLC as a systemd service (port 502, real, no auth) =="
sudo tee /etc/systemd/system/fathomline-modbus.service >/dev/null <<EOF
[Unit]
Description=Fathomline Engine Room -- Modbus TCP PLC simulator
After=network.target

[Service]
Type=simple
Environment=CTF_SECRET=${RELEASE_SECRET}
ExecStart=${PYTHON3_PATH} /opt/app/modbus_engineroom.py
Restart=always
RestartSec=2
AmbientCapabilities=CAP_NET_BIND_SERVICE

[Install]
WantedBy=multi-user.target
EOF

echo "== Installing the HMI web panel as a systemd service (port 8080, runs as hmi) =="
sudo tee /etc/systemd/system/fathomline-hmi.service >/dev/null <<EOF
[Unit]
Description=Fathomline Engine Room -- HMI control panel
After=network.target fathomline-modbus.service

[Service]
Type=simple
User=hmi
Environment=FLAG7=$(flag 7)
Environment=MODBUS_HOST=127.0.0.1
Environment=MODBUS_PORT=502
ExecStart=${PYTHON3_PATH} /opt/app/hmi_app.py
Restart=always
RestartSec=2

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable fathomline-modbus fathomline-hmi
sudo systemctl restart fathomline-modbus
sleep 2
sudo systemctl restart fathomline-hmi

echo "== Waiting for the Modbus server to come up =="
for i in $(seq 1 30); do
    python3 -c "import socket; socket.create_connection(('127.0.0.1', 502), timeout=1).close()" 2>/dev/null && break
    sleep 1
done

echo "== Waiting for the HMI to come up =="
for i in $(seq 1 30); do
    curl -s -o /dev/null http://127.0.0.1:8080/ && break
    sleep 1
done

echo "Done."
