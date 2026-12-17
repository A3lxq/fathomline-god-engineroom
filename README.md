# Fathomline -- Engine Room

![banner](banner.jpeg)

**Difficulty: God tier.** The eighth and final, capstone tier in
**Fathomline**, a network-protocol-exploitation game -- a separate
ladder from [The Halcyon Protocol](https://github.com/A3lxq?tab=repositories&q=synnefo-)
series, telling one escalating security engagement against a regional
ferry/cargo shipping operator whose shoreside IT network and ships'
own operational-technology network were never properly segmented.
Each Fathomline tier is self-contained -- there's nothing to carry
forward from the earlier boxes in this ladder, and this one closes it
out.

This box: the operator's actual engine-room control system -- a real
Modbus TCP PLC (port 502) simulating an engine-control skid (RPM
setpoint, fuel valve, safety-interlock bypass, overspeed/unsafe-fuel
alarms), reachable with **zero authentication**, because Modbus TCP
has never had one in over thirty years of real industrial use. Reading
state leaks three flags straight out of real coils/registers. Writing
state -- flipping a maintenance bypass coil and pushing the RPM
setpoint past what the (simulated) engine can safely sustain -- drives
the controller's own background control logic into two real unsafe
conditions, each of which the controller logs by actually writing a
flag into its own holding registers. A second, distinct real Modbus
function code (a legacy "Report Slave ID" call used by real
serial-to-Ethernet RTU gateways) leaks a sixth. From there, a small
"Engine Room Control Panel" HMI web app -- found reachable on the same
segment -- has exactly one feature past its read-only dashboard: a
"Run Diagnostic" `ping` tool that shells out with the operator-supplied
host completely unsanitized, a real OS command injection. That gets a
foothold as the HMI's own low-privilege service account, and from
there a narrow, long-forgotten passwordless `sudo` grant on a Python
interpreter -- a real GTFOBins escalation -- reaches root.

> "A protocol with no authentication, carrying commands that can
> genuinely move an engine past its limits." -- see
> [`STORY.md`](STORY.md) for the final case file.

## A note on DNP3

This box's design brief called for Modbus *and*, if practical, a real
DNP3 outstation as a second ICS protocol. A genuinely working,
confidently-verifiable minimal DNP3 outstation did not come together
reliably in the time available for this box -- DNP3's link/transport/
application-layer framing is a meaningfully bigger lift than Modbus
TCP's, and a half-working implementation would be worse than an
honest substitution. Per this box's own design brief (which explicitly
allows this), flag 6 instead uses a second, genuinely distinct real
Modbus mechanism -- function code `0x11` (Report Slave ID), a real,
if legacy, function implemented by real serial-to-TCP RTU gateways,
with a completely different request/response shape (no address or
quantity fields at all) from the read/write register and coil access
used for flags 1-5. Nothing about flag 6 is simulated or faked; it's a
second real wire-level Modbus vector standing in for a second ICS
protocol.

## The flag chain

All 10 flags are genuinely live and reachable over the wire -- real
Modbus TCP reads and writes against a real (from-scratch, spec-
faithful) Modbus TCP server, a real OS command injection, and a real
`sudo`/GTFOBins root escalation. No decoys, nothing shaped like a flag
is fake.

1. **Flag 1 -- Modbus recon, holding registers.** `FC03` (Read Holding
   Registers) against addresses `10-49` returns the PLC's own
   ASCII asset-tag string -- a flag nobody scrubbed before shipping
   this config.
2. **Flag 2 -- Modbus recon, coils.** `FC01` (Read Coils) against
   addresses `100-219` (120 coils = 15 bytes) returns a bit-packed
   ASCII string -- a technician's diagnostic note, encoded one bit per
   coil instead of a register, because nothing stopped them.
3. **Flag 3 -- Modbus recon, input registers.** `FC04` (Read Input
   Registers) against addresses `40-79` returns a maintenance-log
   string containing a flag.
4. **Flag 4 -- forcing a real overspeed trip.** Writing coil `2`
   (`FC05`, the safety-interlock bypass) to `1` and then holding
   register `0` (`FC06`, the RPM setpoint) to an unsafe value lets the
   PLC's own background governor logic actually ramp simulated RPM
   past its overspeed threshold -- the controller's own logic reacts
   by writing a flag into previously-blank holding registers
   (`60-99`), which a follow-up `FC03` read recovers.
5. **Flag 5 -- forcing an unsafe fuel/RPM combination.** Also writing
   coil `1` (fuel valve open) to `1` while the interlock stays bypassed
   and RPM is elevated trips a second, distinct unsafe condition,
   logged by the controller into holding registers `110-149`.
6. **Flag 6 -- the second ICS vector.** Modbus function code `0x11`
   (Report Slave ID) -- a real function used by serial-to-Ethernet RTU
   gateways to self-identify -- returns a device string containing a
   flag. See the DNP3 note above for why this, specifically, is the
   box's second protocol-level vector.
7. **Flag 7 -- the HMI's own ops note.** The Engine Room Control
   Panel's dashboard (plain HTTP) ships an HTML comment left in by
   whoever built it, admitting the `/maintenance` diagnostic console
   (also hinted at in `robots.txt`) was never supposed to stay
   reachable past the yard period -- and leaking a flag in the same
   note.
8. **Flag 8 -- the foothold.** `/maintenance`'s "Run Diagnostic" tool
   builds a `ping` shell command directly from the submitted `host`
   field with no sanitization at all -- real OS command injection,
   e.g. `host=127.0.0.1; cat /home/hmi/user.txt`, running as the HMI
   app's own low-privilege `hmi` account.
9. **Flag 9 -- the next grant.** The same account's own notes
   (readable the same way) describe a passwordless `sudo` grant on a
   Python interpreter, handed out for a one-off inventory script years
   ago and never narrowed.
10. **Flag 10 -- root.** The real GTFOBins Python escalation
    (`sudo python3 -c "..."`) reads `/root/root.txt` directly, over the
    exact same command-injection channel -- no separate login needed.

## Running it

This box is built and provisioned per-team by
[ctf-orchestrator](https://github.com/A3lxq/CTF-orchestrator) (Docker
or Kubernetes backend) -- this repo holds the box's own source
(`docker/Dockerfile`, `docker/entrypoint.sh`, the per-team
`CTF_SECRET`/HMAC flag scheme) which the orchestrator pulls in as a git
submodule under its own `boxes-src/fathomline-god-engineroom/`.

To build and run it standalone for testing:
```bash
cd docker
docker build -t ctf-boxes/fathomline-god-engineroom:latest -f Dockerfile ..
docker run -d -e CTF_SECRET=<any-string> -p 502:502 -p 8080:8080 \
    ctf-boxes/fathomline-god-engineroom:latest
```

Then, against the real, unauthenticated Modbus PLC and the real HMI:
```bash
# any real Modbus client works -- pymodbus, mbpoll, modbus-cli, this
# repo's own vm/scripts/modbus_verify_tool.py, or Wireshark's dissector
python3 -c "
import socket, struct
s = socket.create_connection(('<host>', 502))
s.sendall(struct.pack('>HHHBBHH', 1, 0, 6, 0, 3, 10, 40))
print(s.recv(256))
"

curl http://<host>:8080/
curl http://<host>:8080/robots.txt
curl -d 'host=127.0.0.1; id' http://<host>:8080/maintenance
```

## Flag format

`HLC{xxxxxxxxxx}` -- submit exactly as found.

## Rules

- No decoy flags: everything matching the flag format is real and counts.
- Don't attack this box over a shared or public network. It genuinely
  accepts unauthenticated Modbus writes -- treat it like the live
  industrial control traffic it's modeled on.

## More

- [`STORY.md`](STORY.md) -- the final in-universe case file
- [`vm/README.md`](vm/README.md) -- native VM/OVA build details
