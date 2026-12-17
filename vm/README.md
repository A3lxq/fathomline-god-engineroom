# VM / OVA -- Engine Room

Guest OS: **Ubuntu Server 24.04 LTS** (official cloud image), via
QEMU/KVM + cloud-init (NoCloud). Native build -- the exact same
from-scratch Modbus TCP PLC simulator (`docker/modbus_engineroom.py`)
and the exact same Flask HMI app (`docker/hmi_app.py`) as the Docker
build, run as systemd services instead of container processes. No
Docker anywhere in this build. The Modbus recon/write-escalation/
second-vector chain and the HMI command-injection/sudo chain are
identical to the Docker build on this box -- no capability
substitution was needed (the Modbus service binds port 502 via
`AmbientCapabilities=CAP_NET_BIND_SERVICE` in its own systemd unit
instead of running fully as root, which is a *tighter* grant than the
Docker build's root process, not a weaker substitute).

Flags are **static**, baked in once at provisioning time from a fixed
release secret (not a per-deployment secret like the Docker build
uses) -- every copy of the exported OVA has the same flags. The
release secret itself is never committed; `organizer/release-secret.txt`
(gitignored) holds it, and `organizer/verify.py` uses it to check
submissions.

## Layout

```
vm/
    images/            base cloud image (downloaded, gitignored, large)
    cloud-init/        user-data.yaml, meta-data.yaml, network-config.yaml
                       (committed -- this IS the reproducible setup)
    seed/              generated cloud-init seed.img (gitignored)
    disks/             the VM's writable qcow2 disk (gitignored, large)
    keys/              build-only SSH keypair (gitignored -- never shared
                       with players; regenerate your own if rebuilding)
    scripts/
        box.sh                  full build in one command (create -> boot
                                 -> provision -> verify -> export -> OVA)
        create-disk.sh           build the disk + seed from the base image
        boot-vm.sh               start the VM (host-only networking,
                                 forwards SSH + the real Modbus port +
                                 the real HMI HTTP port to the host)
        stop-vm.sh               clean shutdown
        provision.sh             (host) deploy the challenge via SSH
        remote-provision.sh      (runs inside the VM) actual setup logic --
                                 the same real Modbus PLC + HMI app as the
                                 Docker build, as systemd services
        modbus_verify_tool.py   host-side Modbus + HTTP exploitation tool
                                 used by verify.sh (stands in for a real
                                 player's own attacking machine) -- drives
                                 the real protocol directly against the
                                 VM's forwarded ports, never nested in SSH
        verify.sh                proves all 10 flags work: real Modbus
                                 reads/writes, a real second Modbus vector,
                                 a real OS command injection, and a real
                                 sudo/GTFOBins root escalation
        export-vm.sh             snapshot + flatten to a standalone qcow2
        export-ova.sh             package that into a standard OVA
```

## Build from source

```
cd vm
# put ubuntu-24.04-server-cloudimg-amd64.img in images/ first
# put your own ed25519 keypair in keys/ctfbuilder_ed25519[.pub],
# and reference the .pub in cloud-init/user-data.yaml
# generate a release secret: openssl rand -hex 32 > ../organizer/release-secret.txt
./scripts/box.sh
```

Or run the individual steps by hand (same sequence `box.sh` runs):
`create-disk.sh` -> `boot-vm.sh` -> `provision.sh` -> `verify.sh` ->
`export-vm.sh` -> `export-ova.sh`.

Before committing or uploading, run `../scripts/check-flag-leak.sh`
from the repo root to confirm no real flag value ever landed in the
tracked source tree.

## A note on ports

This box needs two real service ports reachable, beyond SSH:
`502/tcp` for the real, unauthenticated Modbus TCP PLC, and `8080/tcp`
for the HMI web panel. Whatever networking mode you import the OVA
with (bridged, NAT with explicit port-forwards, host-only lab
segment), make sure both are reachable -- `boot-vm.sh`'s own QEMU
user-mode NAT forwards them to the host at `15020` and `18080`
respectively for local build/testing.

## Using the pre-built OVA

Download the `.ova` from this repo's Releases page, then File > Import
Appliance in VirtualBox (or Open in VMware Workstation/Fusion). Power
it on and wait for boot (a minute or so) -- everything is already set
up, nothing to configure. Find its IP (depends on your chosen
networking mode), and start with a real Modbus client against port
502, and a browser against port 8080.

**This is an intentionally vulnerable machine. Import it only on an
isolated network -- it genuinely accepts unauthenticated Modbus TCP
writes that can drive its simulated engine into unsafe states, and its
HMI panel genuinely executes injected OS commands.**
