# Car Thing Rack Monitor

Turn a discontinued **Spotify Car Thing** into a touchscreen status display for a 10" homelab rack.

The Car Thing runs a fullscreen Chromium kiosk, holds onto a 1U faceplate with magnets, and is
hosted by a **Raspberry Pi Zero 2 W** with a **Waveshare Ethernet/USB HUB HAT (B)** mounted behind
the panel, so the display runs wired from the rack switch.

> **Status:** working, personal project. The button patches here are the current working state;
> a cleaner v1.0 installer (proper config fields, viewer orientation setting, uninstall) is in progress.
> Provided as-is, with no support promised.

## What's in this repo

| Folder | Contents |
|---|---|
| [`docs/flashing.md`](docs/flashing.md) | Backing up and flashing the Car Thing with the kiosk image |
| [`docs/host-setup.md`](docs/host-setup.md) | Setting up the Pi Zero 2 W host (Bullseye), Wi-Fi, Ethernet HAT |
| [`docs/troubleshooting.md`](docs/troubleshooting.md) | Every problem hit along the way and its fix |
| [`patches/`](patches/) | Changes to the kiosk: top buttons switch sites, smarter back button, landscape web viewer |

## Get the faceplate

The print files (STEP, STL and a Bambu print profile) are on:

- **Printables:** _link coming soon_ <!-- PRINTABLES_LINK -->
- **MakerWorld:** _link coming soon_ <!-- MAKERWORLD_LINK -->

## Hardware

- Spotify Car Thing
- Raspberry Pi Zero 2 W
- Waveshare ETH/USB HUB HAT (B), with its included standoffs
- 12x 10 x 2.6 mm N52 disc magnets (6 pockets, 2 stacked)
- 4x M2.5 heat-set inserts (M2.5 x 4 mm long x 3.5 mm OD) + M2.5 screws
- USB-A to USB-C data cable (HAT to Car Thing)
- 5V 2.5A micro USB power supply for the Pi
- 10" rack (designed and tested in a DeskPi RackMate T1 Plus)

## The faceplate

- 1U panel, 254 x 43.7 x 4 mm, slotted rack holes on standard 10" spacing
- Magnet grid: 6 pockets (10.1 mm), 3 x 2, two 10 x 2.6 mm magnets stacked per pocket
- Pi posts: 4x 7 mm OD, 10 mm tall, 3.2 mm holes for heat-set inserts, 58 x 23 mm pattern
- USB-C cable pass-through
- The Car Thing (64 mm tall) overhangs the 1U panel by about 10 mm above and below on purpose.
  Mount it in the **top U**, with at least **0.5U free below it** (a 0.5U patch panel or blank).

See [Get the faceplate](#get-the-faceplate) for the print files.

Printed in eSUN PLA+ on a Bambu P1S: 0.2 mm layers, 2 walls, 15% gyroid, auto supports from the
build plate only, front face down. About 38 g and 1 h 15 min.

## Software stack

- **Car Thing:** [superbird-debian-kiosk](https://github.com/bishopdynamics/superbird-debian-kiosk)
  v2.0 (landscape) by bishopdynamics, flashed with the
  [ThingLabs fork of superbird-tool](https://github.com/thinglabsoss/superbird-tool)
- **Pi Zero 2 W:** Raspberry Pi OS Lite (Legacy Bullseye, 64-bit) running the kiosk's host setup
  (`prep_host.sh`): USB networking, internet sharing for the Car Thing, port forwards,
  Host Maintenance Center
- **This repo's patches** (see [`patches/`](patches/)):
  - Top buttons 1-4 (and **m**) each load a different site, fullscreen in the kiosk tab
  - Back button closes an extra tab if one opened, otherwise steps back through the page history
  - Home Assistant is skipped when no token is set (it still works if you configure it)
  - Dial is unassigned (scrolling with it stutters without GPU acceleration; touch scrolling works well)
  - Web UI screen viewer shows landscape instead of a portrait box

## Security notes

- The host Pi runs Bullseye, which no longer gets security updates. Keep it on a trusted LAN,
  never forward its ports to the internet, and don't add other services to it.
- The kiosk browser runs with its sandbox disabled and ignores certificate errors (that's how the
  image ships). Only point it at sites you trust on your own network.
- Chromium DevTools is reachable on the LAN through the host (port 9223). Anyone on your network can
  control the kiosk browser through it.
- Change the default `superbird` passwords: Car Thing SSH (port 2022 via the host) and VNC.

## Credits and license

- Kiosk image and host scripts: [bishopdynamics/superbird-debian-kiosk](https://github.com/bishopdynamics/superbird-debian-kiosk) (MIT)
- Flashing tool: [ThingLabsOSS/superbird-tool](https://github.com/thinglabsoss/superbird-tool), fork of bishopdynamics/superbird-tool
- Scripts and docs in this repo: MIT (see [`LICENSE`](LICENSE))
- Faceplate design (on Printables and MakerWorld): CC BY-NC 4.0, an original design by fordno

**How this was made:** The faceplate is my own design in Fusion 360. The patch scripts and
documentation were written with help from Claude (Anthropic) and tested by me on the actual
hardware. Every fix in `docs/troubleshooting.md` comes from a real problem I hit during the build.

Not affiliated with or endorsed by Spotify. "Spotify" and "Car Thing" are trademarks of Spotify AB.
Back up your Car Thing before flashing it.
