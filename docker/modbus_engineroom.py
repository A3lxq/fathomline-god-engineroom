#!/usr/bin/env python3
"""
Fathomline -- Engine Room: a real Modbus TCP server (port 502) simulating an
engine-room PLC, plus the background "governor" loop that reacts to real
writes the same way a real PLC's ladder logic would.

This is a from-scratch, spec-faithful Modbus TCP implementation (MBAP
header + standard PDUs) rather than a library like pymodbus -- a deliberate
design choice (the box's design brief explicitly allows either) made for
dependency-free reliability: zero pip packages are required to EXPLOIT this
service, same as a real Modbus TCP device. It is wire-compatible with any
real Modbus client (pymodbus's own client, mbpoll, modbus-cli, Wireshark's
Modbus dissector, etc.) -- nothing about this is simulated at the protocol
level, only the "engine" behind the registers is a model.

Address map (each of the four Modbus data spaces is its own address range,
starting at 0, exactly like a real device's documentation would list):

Coils (FC01 read, FC05/15 write):
    0   engine RUN (1 = running)
    1   fuel valve OPEN (1 = open)
    2   safety INTERLOCK BYPASS (0 = governor active/safe, 1 = bypassed)
    3   alarm SILENCE
    100-219  (120 coils) -- static bit-packed ASCII of flag 2 (a "diagnostic
             shift register" a technician apparently used to stash a note)

Discrete inputs (FC02 read-only):
    0   OVERSPEED alarm active
    1   UNSAFE FUEL/RPM alarm active
    2   general alarm (0 OR 1)

Holding registers (FC03 read, FC06/16 write):
    0   RPM setpoint (governor clamps to SAFE_MAX_SETPOINT unless bypassed)
    1   last event code (informational)
    10-49   (40 regs) -- static ASCII asset-tag/vendor banner -> flag 1
    60-99   (40 regs) -- blank until a real overspeed event fires, then the
            governor itself writes flag 4 here (ASCII)
    110-149 (40 regs) -- blank until a real unsafe fuel+RPM event fires,
            then the governor writes flag 5 here (ASCII)

Input registers (FC04 read-only):
    0   current RPM (simulated)
    1   engine temperature, deg C (simulated)
    40-79   (40 regs) -- static ASCII "maintenance log" -> flag 3

Function code 0x11 (17, Report Slave ID) -- a real, legacy-but-real Modbus
function code implemented by serial-to-TCP RTU gateways to report the
identity of whatever's actually wired up behind them. This box's gateway
answers with a device string that includes flag 6 -- a second, genuinely
distinct Modbus-protocol vector (a different function code/PDU shape
entirely, no address/quantity fields) standing in for a second ICS
protocol: a real minimal DNP3 outstation did not come together reliably in
the time available for this box, so the design leans on a second REAL
Modbus mechanism instead, exactly as this box's own design brief allows --
documented here and in the README rather than faked.
"""
import os
import socket
import struct
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from generate_flags import flag_for  # noqa: E402

HOST = "0.0.0.0"
PORT = 502

SAFE_MAX_SETPOINT = 900
OVERSPEED_RPM_THRESHOLD = 1000
UNSAFE_FUEL_RPM_THRESHOLD = 400
TICK_SECONDS = 0.3
APPROACH_FACTOR = 0.3

N_COILS = 256
N_DISCRETE = 16
N_HOLDING = 160
N_INPUT = 96

# Modbus exception codes
EXC_ILLEGAL_FUNCTION = 0x01
EXC_ILLEGAL_ADDRESS = 0x02
EXC_ILLEGAL_VALUE = 0x03


def pack_ascii_to_regs(text: str, n_regs: int):
    data = text.encode("ascii")
    data = data + b" " * (n_regs * 2 - len(data)) if len(data) < n_regs * 2 else data[: n_regs * 2]
    regs = []
    for i in range(0, len(data), 2):
        regs.append((data[i] << 8) | data[i + 1])
    return regs


def unpack_ascii_from_regs(regs):
    out = bytearray()
    for r in regs:
        out.append((r >> 8) & 0xFF)
        out.append(r & 0xFF)
    return out.decode("ascii", errors="replace").rstrip(" \x00")


def string_to_bits(text: str):
    """MSB-first per byte, bytes in string order -- bit i corresponds to
    byte i//8, bit position (7 - i%8)."""
    bits = []
    for ch in text.encode("ascii"):
        for b in range(7, -1, -1):
            bits.append((ch >> b) & 1)
    return bits


class EngineRoomState:
    def __init__(self, secret: str):
        self.lock = threading.Lock()
        self.secret = secret

        self.coils = [False] * N_COILS
        self.discrete = [False] * N_DISCRETE
        self.holding = [0] * N_HOLDING
        self.input_regs = [0] * N_INPUT

        # Defaults: a live, already-operating engine room.
        self.coils[0] = True  # engine running
        self.coils[1] = False  # fuel valve closed (trip-safe default)
        self.coils[2] = False  # interlock active (safe)
        self.coils[3] = False  # alarms not silenced
        self.holding[0] = 400  # cruise setpoint

        flag1 = flag_for(1, secret)
        flag2 = flag_for(2, secret)
        flag3 = flag_for(3, secret)
        self.flag4 = flag_for(4, secret)
        self.flag5 = flag_for(5, secret)
        self.flag6 = flag_for(6, secret)

        tag = f"PLC-04 asset tag={flag1}"
        for i, v in enumerate(pack_ascii_to_regs(tag, 40)):
            self.holding[10 + i] = v

        log = f"maint log note={flag3}"
        for i, v in enumerate(pack_ascii_to_regs(log, 40)):
            self.input_regs[40 + i] = v

        bits = string_to_bits(flag2)
        for i, bit in enumerate(bits):
            self.coils[100 + i] = bool(bit)

        self.current_rpm = 400.0
        self.flag4_written = False
        self.flag5_written = False

    def governor_tick(self):
        with self.lock:
            setpoint = self.holding[0]
            run = self.coils[0]
            bypass = self.coils[2]
            valve_open = self.coils[1]

            effective_setpoint = setpoint if bypass else min(setpoint, SAFE_MAX_SETPOINT)
            target = effective_setpoint if run else 0

            self.current_rpm += (target - self.current_rpm) * APPROACH_FACTOR
            if self.current_rpm < 0:
                self.current_rpm = 0.0

            temp_c = 55.0 + self.current_rpm * 0.025
            self.input_regs[0] = int(round(self.current_rpm)) & 0xFFFF
            self.input_regs[1] = int(round(temp_c)) & 0xFFFF

            overspeed = self.current_rpm > OVERSPEED_RPM_THRESHOLD
            unsafe_fuel = valve_open and bypass and self.current_rpm > UNSAFE_FUEL_RPM_THRESHOLD

            self.discrete[0] = overspeed
            self.discrete[1] = unsafe_fuel
            self.discrete[2] = overspeed or unsafe_fuel

            if overspeed and not self.flag4_written:
                msg = f"overspeed trip flag={self.flag4}"
                for i, v in enumerate(pack_ascii_to_regs(msg, 40)):
                    self.holding[60 + i] = v
                self.holding[1] = 0x4F
                self.flag4_written = True

            if unsafe_fuel and not self.flag5_written:
                msg = f"unsafe fuel/rpm flag={self.flag5}"
                for i, v in enumerate(pack_ascii_to_regs(msg, 40)):
                    self.holding[110 + i] = v
                self.holding[1] = 0x5A
                self.flag5_written = True

    def report_slave_id_payload(self) -> bytes:
        text = f"FATHOMLINE-RTU-GATEWAY/2.1 unit=ENGINEROOM-04 svc-tag={self.flag6}"
        return bytes([0xFF]) + text.encode("ascii")


def governor_loop(state: EngineRoomState):
    while True:
        try:
            state.governor_tick()
        except Exception as exc:  # pragma: no cover - defensive
            print(f"[governor] error: {exc}", file=sys.stderr)
        time.sleep(TICK_SECONDS)


def build_exception(function_code: int, exc_code: int) -> bytes:
    return struct.pack(">BB", function_code | 0x80, exc_code)


def handle_pdu(state: EngineRoomState, pdu: bytes) -> bytes:
    if len(pdu) < 1:
        return build_exception(0x00, EXC_ILLEGAL_FUNCTION)
    fc = pdu[0]

    with state.lock:
        if fc == 0x01 or fc == 0x02:  # Read Coils / Read Discrete Inputs
            if len(pdu) < 5:
                return build_exception(fc, EXC_ILLEGAL_VALUE)
            addr, qty = struct.unpack(">HH", pdu[1:5])
            src = state.coils if fc == 0x01 else state.discrete
            if qty < 1 or qty > 2000 or addr + qty > len(src):
                return build_exception(fc, EXC_ILLEGAL_ADDRESS)
            bits = src[addr: addr + qty]
            byte_count = (qty + 7) // 8
            out = bytearray(byte_count)
            for i, bit in enumerate(bits):
                if bit:
                    out[i // 8] |= 1 << (i % 8)
            return struct.pack(">BB", fc, byte_count) + bytes(out)

        if fc == 0x03 or fc == 0x04:  # Read Holding / Input Registers
            if len(pdu) < 5:
                return build_exception(fc, EXC_ILLEGAL_VALUE)
            addr, qty = struct.unpack(">HH", pdu[1:5])
            src = state.holding if fc == 0x03 else state.input_regs
            if qty < 1 or qty > 125 or addr + qty > len(src):
                return build_exception(fc, EXC_ILLEGAL_ADDRESS)
            regs = src[addr: addr + qty]
            out = struct.pack(">BB", fc, qty * 2)
            for r in regs:
                out += struct.pack(">H", r & 0xFFFF)
            return out

        if fc == 0x05:  # Write Single Coil
            if len(pdu) < 5:
                return build_exception(fc, EXC_ILLEGAL_VALUE)
            addr, val = struct.unpack(">HH", pdu[1:5])
            if addr >= len(state.coils):
                return build_exception(fc, EXC_ILLEGAL_ADDRESS)
            if val not in (0x0000, 0xFF00):
                return build_exception(fc, EXC_ILLEGAL_VALUE)
            state.coils[addr] = val == 0xFF00
            return pdu[:5]

        if fc == 0x06:  # Write Single Register
            if len(pdu) < 5:
                return build_exception(fc, EXC_ILLEGAL_VALUE)
            addr, val = struct.unpack(">HH", pdu[1:5])
            if addr >= len(state.holding):
                return build_exception(fc, EXC_ILLEGAL_ADDRESS)
            state.holding[addr] = val
            return pdu[:5]

        if fc == 0x0F:  # Write Multiple Coils
            if len(pdu) < 6:
                return build_exception(fc, EXC_ILLEGAL_VALUE)
            addr, qty, byte_count = struct.unpack(">HHB", pdu[1:6])
            values = pdu[6:6 + byte_count]
            if addr + qty > len(state.coils) or len(values) < byte_count:
                return build_exception(fc, EXC_ILLEGAL_ADDRESS)
            for i in range(qty):
                bit = (values[i // 8] >> (i % 8)) & 1
                state.coils[addr + i] = bool(bit)
            return struct.pack(">BHH", fc, addr, qty)

        if fc == 0x10:  # Write Multiple Registers
            if len(pdu) < 6:
                return build_exception(fc, EXC_ILLEGAL_VALUE)
            addr, qty, byte_count = struct.unpack(">HHB", pdu[1:6])
            values = pdu[6:6 + byte_count]
            if addr + qty > len(state.holding) or len(values) < qty * 2:
                return build_exception(fc, EXC_ILLEGAL_ADDRESS)
            for i in range(qty):
                reg = struct.unpack(">H", values[i * 2: i * 2 + 2])[0]
                state.holding[addr + i] = reg
            return struct.pack(">BHH", fc, addr, qty)

        if fc == 0x11:  # Report Slave ID -- the second, distinct ICS vector
            payload = state.report_slave_id_payload()
            return struct.pack(">BB", fc, len(payload)) + payload

        return build_exception(fc, EXC_ILLEGAL_FUNCTION)


def handle_connection(conn: socket.socket, state: EngineRoomState):
    conn.settimeout(30)
    try:
        while True:
            header = recv_exact(conn, 6)
            if header is None:
                return
            txn_id, proto_id, length = struct.unpack(">HHH", header)
            if length < 1 or length > 260:
                return
            rest = recv_exact(conn, length)
            if rest is None:
                return
            unit_id = rest[0]
            pdu = rest[1:]
            resp_pdu = handle_pdu(state, pdu)
            resp = struct.pack(">HHH", txn_id, proto_id, len(resp_pdu) + 1) + bytes([unit_id]) + resp_pdu
            conn.sendall(resp)
    except (ConnectionResetError, BrokenPipeError, socket.timeout, OSError):
        pass
    finally:
        try:
            conn.close()
        except OSError:
            pass


def recv_exact(conn: socket.socket, n: int):
    buf = b""
    while len(buf) < n:
        chunk = conn.recv(n - len(buf))
        if not chunk:
            return None
        buf += chunk
    return buf


def serve(state: EngineRoomState):
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((HOST, PORT))
    srv.listen(16)
    print(f"[modbus] listening on {HOST}:{PORT}", flush=True)
    while True:
        conn, addr = srv.accept()
        t = threading.Thread(target=handle_connection, args=(conn, state), daemon=True)
        t.start()


def main():
    secret = os.environ.get("CTF_SECRET")
    if not secret:
        print("CTF_SECRET not set", file=sys.stderr)
        sys.exit(1)
    state = EngineRoomState(secret)
    threading.Thread(target=governor_loop, args=(state,), daemon=True).start()
    serve(state)


if __name__ == "__main__":
    main()
