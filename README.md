# TrueNAS Thermal UI

A native Thermal Console page for the TrueNAS admin interface. The patch adds
a sidebar entry and uses the authenticated TrueNAS WebSocket session to show
CPU and disk temperatures and system information.

## Status

The initial patch targets TrueNAS WebUI 25.10.9 and its production Angular
build completed successfully. The page has not been deployed to the NAS.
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

TrueNAS 25.10.9 has a read-only system filesystem. The supported custom app
interface cannot replace the native admin UI. Deploying this patch requires
a custom TrueNAS system image or an unsupported modification to the installed
UI. A custom image needs its own build, upgrade and recovery process.
The workflow builds UI assets only and never changes a NAS.

Keep the existing NAS Thermal Console available while developing a supported
deployment plan. Review the upstream release and recovery path before any
system image installation.

## Discussion topics

Join the [design discussion](https://github.com/shailendra-burman/truenas-thermal-ui/discussions/2) for proposals, sensor support,
release compatibility and deployment planning. Use issues for actionable
release failures and implementation work.
