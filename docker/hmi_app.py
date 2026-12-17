#!/usr/bin/env python3
"""
Fathomline -- Engine Room Control Panel.

A small Flask HMI that any real engine-room workstation browser would be
pointed at: a read-only dashboard (polls the box's own real Modbus server
over the network, exactly like a real SCADA/HMI client would) plus one
"Run Diagnostic" maintenance tool that shells out to `ping` with the
operator-supplied host -- and does not sanitize it at all. That is a real,
unescaped OS command injection (not a simulated one): whatever the
`host` form field contains is concatenated straight into a shell command
string passed to `subprocess.run(..., shell=True)`.

This process is started by entrypoint.sh already running AS the
unprivileged `hmi` OS account (see docker/entrypoint.sh /
vm/scripts/remote-provision.sh) -- so the command injection's blast radius
is exactly that account's own privileges, not root, which is the whole
point of the sudo/GTFOBins step that follows it.
"""
import os
import socket
import struct
import subprocess

from flask import Flask, request, Response

app = Flask(__name__)

FLAG7 = os.environ.get("FLAG7", "HLC{0000000000}")
MODBUS_HOST = os.environ.get("MODBUS_HOST", "127.0.0.1")
MODBUS_PORT = int(os.environ.get("MODBUS_PORT", "502"))


def modbus_read_input_registers(addr: int, qty: int):
    """A tiny real Modbus TCP client call (FC04) -- used only so the
    dashboard can show genuinely-live RPM/temp numbers pulled from the
    box's own real Modbus server, the same way a real HMI would."""
    with socket.create_connection((MODBUS_HOST, MODBUS_PORT), timeout=3) as s:
        pdu = struct.pack(">BHH", 0x04, addr, qty)
        req = struct.pack(">HHH", 1, 0, len(pdu) + 1) + b"\x00" + pdu
        s.sendall(req)
        header = s.recv(6)
        _, _, length = struct.unpack(">HHH", header)
        rest = s.recv(length)
        resp_pdu = rest[1:]
        byte_count = resp_pdu[1]
        regs = []
        for i in range(0, byte_count, 2):
            regs.append(struct.unpack(">H", resp_pdu[2 + i: 4 + i])[0])
        return regs


INDEX_PAGE = """<!doctype html>
<html>
<head><title>Fathomline -- Engine Room Control Panel</title></head>
<body style="font-family: monospace; background:#0b0f14; color:#c9d6df; padding:2em;">
<h1>MV Calder Strait -- Engine Room Control Panel</h1>
<p>Vessel ops/telemetry dashboard. Read-only view below.</p>
<table border="1" cellpadding="6">
<tr><th>RPM</th><th>Engine Temp (C)</th></tr>
<tr><td>{rpm}</td><td>{temp}</td></tr>
</table>
<p style="color:#55606a;">Internal use only. Refresh for current readings.</p>
<!--
  ops note (2041-10-02): maintenance diagnostic console left reachable at
  /maintenance -- was only supposed to be enabled during the yard period.
  file a ticket to pull it before we're back in service. ref={flag7}
-->
</body>
</html>"""

MAINTENANCE_PAGE = """<!doctype html>
<html>
<head><title>Engine Room -- Maintenance Diagnostics</title></head>
<body style="font-family: monospace; background:#0b0f14; color:#c9d6df; padding:2em;">
<h1>Maintenance Diagnostics</h1>
<p>Run a connectivity check against a sensor-node host or IP.</p>
<form method="POST">
  <input name="host" value="{host}" style="width:20em;">
  <button type="submit">Run Diagnostic</button>
</form>
<pre style="background:#111; padding:1em; white-space:pre-wrap;">{output}</pre>
</body>
</html>"""


@app.route("/robots.txt")
def robots():
    return Response("User-agent: *\nDisallow: /maintenance\n", mimetype="text/plain")


@app.route("/")
def index():
    try:
        regs = modbus_read_input_registers(0, 2)
        rpm, temp = regs[0], regs[1]
    except Exception:
        rpm, temp = "unavailable", "unavailable"
    return INDEX_PAGE.format(rpm=rpm, temp=temp, flag7=FLAG7)


@app.route("/maintenance", methods=["GET", "POST"])
def maintenance():
    output = ""
    host = ""
    if request.method == "POST":
        host = request.form.get("host", "")
        # Deliberately, genuinely vulnerable: shell=True with unsanitized
        # user input concatenated straight into the command string.
        cmd = "ping -c 1 -W 2 " + host
        try:
            result = subprocess.run(
                cmd, shell=True, capture_output=True, text=True, timeout=15
            )
            output = (result.stdout or "") + (result.stderr or "")
        except Exception as exc:
            output = f"error: {exc}"
    return MAINTENANCE_PAGE.format(host=host, output=output)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
