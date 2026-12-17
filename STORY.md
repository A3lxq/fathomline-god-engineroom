# Case File 8: Engine Room

Case File 7 closed with a file and a bad feeling, and Teodor Ibarra
turning both into an answer nobody at the carrier wanted but everyone
needed: exactly what happened on the wire, laid out plainly enough
that a non-technical claims adjuster could read it. That report is
filed now. The insurance renewal is no longer blocked. By every normal
measure, the engagement is over.

Teodor asked for one more day anyway. Not because the contract
requires it -- it doesn't, the scope note was signed off a week ago --
but because every finding in seven case files has pointed at the same
unexamined room, and nobody in this engagement has actually walked
into it. Shoreside IT flattened their own network one bad decision at
a time. The ships' bridges, phones, and caches all answered when
asked, because nothing ever taught them not to. But none of that was
ever the part of this ship that can hurt someone. The engine room is.

The operator's engineering super arranges it almost as a courtesy --
access to a diagnostics span off the engine-room PLC network, the
actual programmable controller reading real RPM and fuel-valve state
off a real (if a few decades old) engine control skid, "just so you
can tell us it's fine." Teodor doesn't expect it to be fine, and the
moment he's on the segment he understands why nobody ever worried
about it: the PLC speaks Modbus TCP, the way thousands of them still
do, and Modbus TCP was never given an authentication mechanism in the
thirty-plus years it's existed. Any device that can route a TCP
packet to port 502 can read every coil and register on this
controller, and write to most of them, and the protocol itself has no
concept of asking who's allowed.

Reading is where it starts -- an asset tag nobody thought to protect
sitting in a block of holding registers, a diagnostic note folded
into a shift register's bit pattern, a maintenance log answering a
read request on the input registers like it was designed to be found.
None of that should surprise him by Case File 8. What should, and
does, is what happens when he stops reading and starts writing. A
setpoint register that accepts any value the moment a single coil --
meant to be a maintenance bypass for the governor, left in its
"bypassed" position from some past overhaul and never set back --
tells it writes are now unconstrained. An RPM curve that actually
climbs, in the input registers, toward a number this engine was never
built to sustain. A fuel valve coil that, opened at the same moment,
turns an overspeed condition into something that would have put real
metal and real fuel in the same unsafe state, if this were the real
skid and not a lab mirror of it. The controller logs both events
exactly the way it should -- faithfully, uselessly, to nobody, because
nothing on this network was ever positioned to read those logs except
Teodor, right now, over a protocol that was never asked to prove he
should be allowed to. One more real, if legacy, Modbus function --
the kind a serial-to-Ethernet gateway uses to announce what's actually
wired up behind it -- hands over the last thing this controller knows
about itself, unasked.

A controller that honest can't run a ship's engine room alone, and it
doesn't. A browser tab, left open on the engineering workstation
spanning the same segment, is pointed at something built to make this
PLC usable by a human: an engine room control panel, a dashboard with
exactly one extra feature bolted onto it -- a "run diagnostic" button
that pings whatever host a technician types in. Teodor doesn't need to
guess that it's unsafe. An ops note left in the page's own source,
the kind nobody remembers to delete before a system goes live, all but
says so: this console was never supposed to stay reachable past the
yard period. It takes the host field at its word, hands it to a shell
exactly as typed, and the ping command returns exactly what he asks it
to. From there the shape of this engagement repeats one final time,
the same shape it's had since Case File 1: a narrow grant -- this
account, passwordless, on one interpreter, handed out for one
forgotten inventory script years ago -- that was never narrowed, and
was always going to be enough.

Teodor writes the finding the way he's written all of them: plainly,
without drama, because the facts don't need any. A protocol with no
authentication, carrying commands that can genuinely move an engine
past its limits, reachable from a network segment that was supposed to
be separate and never was. A workstation convenience feature that
executes whatever it's given. A permission nobody remembered granting.
Eight case files, two networks that were never supposed to touch, and
every single time, the system told him exactly what it was and exactly
how far it would let him go -- he only ever had to ask. This is the
last report he'll file for this operator. He doesn't expect it to be
the last time someone builds a system this way. That was never really
the job. The job was just to find this one, this time, before it
found someone else first.
