# TrueNAS Thermal UI

A native Thermal Console and a System → Hardware Inventory page for the
TrueNAS admin interface. Both use the authenticated TrueNAS session.

## Status

The patch targets TrueNAS WebUI 25.10.9. The Thermal Console shows current
readings and six hours of available CPU and disk history. Internal disks are grouped
into hard drives, NVMe drives, and other SSDs. Each group sorts naturally by
display name, with model and serial as fallbacks. External storage stays separate
and uses the same ordering. It groups known
JMicron RAID bridges and devices reported as USB under external storage.
Disk names are saved to the TrueNAS disk description field using disk.update.
The Hardware Inventory page lists system details, graphics, USB, storage and
network interfaces exposed by the TrueNAS API. The standalone console can
provide additional information from Linux sysfs, including PCI and BIOS details.

The latest build was staged for installation on the NAS. Its installation
requires administrator privileges and updates the existing startup task.
Motherboard fan RPM and the full hardware inventory remain in the separate
NAS Thermal Console. The native reporting API on the target NAS does not
expose fan RPM.

The `console/` directory contains the separate read only Linux sensor console,
including hardware inventory. Copy `config.example.json` to a private
configuration directory and provide a unique `THERMAL_TOKEN` of at least
24 characters when starting the container. Mount `/sys` and
`/run/udev/data` read only to expose host sensors and disk identities.
The container does not load drivers or change fan settings.

## Build

Use Node 22 or newer and Yarn 1.22.22.

```sh
git clone --depth 1 --branch TS-25.10.9 https://github.com/truenas/webui.git upstream
git -C upstream apply ../truenas-25.10.9.patch
cd upstream
yarn install --frozen-lockfile
yarn icons
node setup-production-env.js
node --max-old-space-size=8192 node_modules/@angular/cli/bin/ng build --configuration production --base-href /ui/
```

The output is in `upstream/dist`. The patch contains the changes to the
upstream source and is distributed under GPL-3.0 with the accompanying license.

## Release tracking

The GitHub Actions workflow checks upstream WebUI release tags daily. For a
new stable tag it attempts to apply the patch and build the UI. It opens a
tracking issue and uploads the build as an artifact when compilation succeeds.
For successful builds it also proposes a draft pull request with the updated
patch and baseline. The repository must allow Actions to create pull requests.
Run it manually from Actions to build a selected tag. Update `BASE_VERSION`
and replace the patch after reviewing changes for a new release.

## Deployment

TrueNAS 25.10.9 has a read-only system filesystem. The staged installer mounts
the compiled UI from the NVMe dataset over the system UI directory. This is
an unsupported customization. A TrueNAS post initialization task restores
the mount after reboot while the version matches. Disable that task before
unmounting the customization. A custom system image would need its own build,
upgrade and recovery process.
The workflow builds UI assets only and never changes a NAS.

Keep the existing NAS Thermal Console available while developing a supported
deployment plan. Review the upstream release and recovery path before any
system image installation.

## Discussion topics

Join the [design discussion](https://github.com/shailendra-burman/truenas-thermal-ui/discussions/2) for proposals, sensor support,
release compatibility and deployment planning. Use issues for actionable
release failures and implementation work.

## SNAS integration

The [SNAS repository](https://github.com/shailendra-burman/nas-data-ingestion) maintains a combined 25.10.9 WebUI patch including Thermal Console, Hardware Inventory and SNAS. Use its combined build for installations with SNAS. Building and installing the thermal-only patch would remove the SNAS menu. Reconcile both patches when updating the TrueNAS baseline.

## Physical fan inventory

The separate console's Hardware inventory displays `fan_inventory` entries
from its configuration. Record the actual motherboard header, fan model,
connector pin count and cooling zone after inspecting the cabling with power
off. The example records the operator-reported Noctua on FAN1. Its physical
header and pin count are unverified. Drive 4 and Drive 5 being cooler does
not establish which fan cools them.

An optional `sensor_id` is matched to an exact observed fan ID only when
`sensor_verified` is true. Missing readings remain unavailable. Linux
hwmon channel numbers do not establish motherboard header names. Splitters
may expose only one tachometer. Inventory never changes fan speeds.

The ASUS X79-DELUXE manual identifies CHA_FAN1–4 and CPU_FAN/CPU_OPT.
See the [ASUS connector diagram](https://dlcdnets.asus.com/pub/ASUS/mb/LGA2011/X79-Deluxe/E8419_x79_deluxe_um_WEB.pdf#page=56)
for the physical connector layout. Verify the actual connector and fan
before recording pin counts or wiring.

For a host-network container using `container_entry.py`, set
`bind_interface` in the private console configuration to the intended
management interface. The entry point resolves its IPv4 address at startup
and fails if the interface has no address. Alternatively set `bind_host`,
which defaults to all IPv4 interfaces for the host-network entry point, and optionally `bind_port` (default 8110).
Restart the app after an address change. Use a stable DHCP reservation
and an HTTPS proxy for access outside a trusted local network.

Listening on all interfaces exposes the console on every reachable network. Restrict access with firewall rules and an HTTPS proxy. Set `bind_host` explicitly to narrow the listener.

The console includes the standard 12 V four-pin PWM reference. Pin 1 is
ground, pin 2 is power, pin 3 is tachometer feedback and pin 4 is PWM.
Three-pin fans omit PWM. Verify the physical connector and the fan model
before using this reference for wiring.
