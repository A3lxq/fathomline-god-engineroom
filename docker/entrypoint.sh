#!/bin/bash
set -e

: "${CTF_SECRET:?CTF_SECRET must be set}"
export CTF_SECRET

flag() { python3 /opt/app/generate_flags.py "$1"; }

echo "[*] Initializing Fathomline Engine Room (Modbus PLC + HMI panel)..."

# --- hmi OS account: the Flask HMI's own run-as user, and the RCE/privesc target ---
if ! id hmi &>/dev/null; then
    useradd -m -s /bin/bash hmi
fi

flag 8 | tee /home/hmi/user.txt >/dev/null
cat << EOF > /home/hmi/notes.txt
Shift handover notes:
- Diagnostics console at /maintenance only pings -- keep it that way.
- IT gave this account passwordless sudo on python3 years ago for a
  one-off asset-inventory script. Never narrowed it. File a ticket (again).

Flag 9: $(flag 9)
EOF
chown hmi:hmi /home/hmi/user.txt /home/hmi/notes.txt
chmod 600 /home/hmi/user.txt
chmod 644 /home/hmi/notes.txt

PYTHON3_PATH="$(command -v python3)"
cat << EOF > /etc/sudoers.d/hmi
hmi ALL=(ALL) NOPASSWD: ${PYTHON3_PATH}
EOF
chmod 440 /etc/sudoers.d/hmi

flag 10 > /root/root.txt
chmod 600 /root/root.txt

echo "[*] Starting the Modbus TCP engine-room PLC (flags 1, 2, 3, 4, 5, 6) on :502..."
python3 /opt/app/modbus_engineroom.py &

echo "[*] Waiting for the Modbus server to come up..."
for i in $(seq 1 30); do
    python3 -c "import socket; socket.create_connection(('127.0.0.1', 502), timeout=1).close()" 2>/dev/null && break
    sleep 1
done

echo "[*] Starting the Engine Room Control Panel HMI (flags 7, 8, 9, 10) on :8080, as hmi..."
chmod a+rX /opt/app/hmi_app.py
exec su -s /bin/bash hmi -c "FLAG7='$(flag 7)' MODBUS_HOST=127.0.0.1 MODBUS_PORT=502 python3 /opt/app/hmi_app.py"
