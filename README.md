<p align="center"><img src="docs/images/social-preview.png" alt="RackThing: a Car Thing as a touchscreen status display for a 10-inch homelab rack" width="100%"></p>

Turn a discontinued **Spotify Car Thing** into a touchscreen status display for a 10" homelab rack.

The Car Thing runs a fullscreen Chromium kiosk, holds onto a 1U faceplate with magnets, and is
hosted by a **Raspberry Pi Zero 2 W** mounted behind the panel. Add a **Waveshare Ethernet/USB HUB HAT (B)**
to run it wired from the rack switch, or leave it off and use Wi-Fi.

> **Status:** working personal project (see the [changelog](CHANGELOG.md)). Provided as-is, with no support promised.

## Config page

The installer adds a **Kiosk Sites** tab, rack display options, and dark and light themes to the
kiosk's own config page:

| Dark | Light |
|---|---|
| ![Config page, dark theme](docs/images/config-dark.png) | ![Config page, light theme](docs/images/config-light.png) |

The knob wheel, drawn over whatever page is showing (test render):

![Knob site wheel](docs/images/knob-wheel.png)

## What's in this repo

| Folder | Contents |
|---|---|
| [`installer/`](installer/) | The installer: one script that adds everything under [Software stack](#software-stack), and removes it again |
| [`docs/flashing.md`](docs/flashing.md) | Backing up and flashing the Car Thing with the kiosk image |
| [`docs/host-setup.md`](docs/host-setup.md) | Setting up the Pi Zero 2 W host (Bullseye), Wi-Fi, Ethernet HAT |
| [`docs/troubleshooting.md`](docs/troubleshooting.md) | Every problem hit along the way and its fix |
| [`tests/`](tests/) | Installer and kiosk tests against the real upstream kiosk code |

## Get the faceplate

The print files (STEP, STL and a Bambu print profile) are on:

- **Printables:** _link coming soon_ <!-- PRINTABLES_LINK -->
- **MakerWorld:** _link coming soon_ <!-- MAKERWORLD_LINK -->

## Hardware

**Parts**

- Spotify Car Thing
- Raspberry Pi Zero 2 W
- Optional: Waveshare ETH/USB HUB HAT (B) for wired Ethernet. It comes with its own standoffs and
  screws. Without it, the Pi runs on Wi-Fi.
- 12x 10 x 2.6 mm N52 disc magnets (6 pockets, 2 stacked)
- 4x M2.5 heat-set inserts (M2.5 x 4 mm long x 3.5 mm OD), needed either way
- Without the HAT: 2 to 4 M2.5 x 6 mm screws to mount the Pi on the posts
- USB data cable for the Car Thing: USB-A to USB-C with the HAT, or micro USB to USB-C without it
  (into the Pi's USB port, not PWR IN)
- 5V 2.5A micro USB power supply for the Pi
- 10" rack (designed and tested in a DeskPi RackMate T1 Plus)

**Tools:** a soldering iron for the inserts, ideally with an M2.5 heat-set tip (about 230 °C in PLA+)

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
- **This repo's installer** (see [`installer/`](installer/)):
  - A **Kiosk Sites** tab on the config page: one URL per top button (1-4 and **m**), loaded
    fullscreen in the kiosk tab
  - Back button closes an extra tab if one opened, otherwise steps back one page
    (or calls a Home Assistant scene, if you pick that)
  - **Web Viewer Orientation** setting, so the config page's screen viewer matches your screen
  - A **Show Home Assistant settings** switch that hides the Home Assistant tabs when you don't use it
  - Dark and light themes for the config page, with a switch at the top right (or the original look, under **Screen**)
  - Home Assistant is optional: skipped without a token, and the knob and buttons work as before with one
  - **Knob site wheel:** turn the knob to bring up a wheel of up to 8 sites over the page (Buttons 1-4
    plus up to 4 wheel-only sites), press it to open the highlighted one, Back to cancel. Labels and
    icons are learned from each site's page title and icon
  - **Button 5 is a Home button** (back to the Browser URL), or can be given its own site
  - Rack display extras, all off until you turn them on:
    - **Return to the home page** (the Browser URL) after a set number of minutes with no button
      presses or page changes
    - **Night schedule** that dims the screen or turns the backlight off between two times; any
      button press brightens it for 2 minutes
  - Screen Brightness slider tops out at 255 (the stock 256 turns the screen off)
  - The buttons and knob only control the kiosk: the page no longer also gets them as keypresses
    (which typed digits into text boxes and made the knob press click links)
  - A small browser disk cache (the kiosk ships with none), so switching between sites is quicker
  - **Low memory mode** for the Car Thing's 490 MB: compressed swap in RAM (zram) and leaner Chromium
    settings, so heavy sites like Home Assistant don't make the whole device thrash
  - Nothing extra to install on the Car Thing: it uses Python's standard library only

## Install

Before you start, you need:

1. The Car Thing flashed with superbird-debian-kiosk **v2.0**: [docs/flashing.md](docs/flashing.md)
2. The host Pi set up and the Car Thing plugged into it: [docs/host-setup.md](docs/host-setup.md)

Run the installer on **both** devices. It works out which one it's on:

- **Car Thing:** adds the features listed under [Software stack](#software-stack) and restarts the kiosk.
- **Host Pi:** fixes the port forwards so the web UI and Car Thing SSH also work over Ethernet
  (the kiosk's own setup only forwards Wi-Fi), and removes the LAN forward to Chromium DevTools
  (port 9223; keep it with `--keep-devtools`).

From your computer, with this repo downloaded (**Code → Download ZIP**) and extracted:

```bash
# 1. host Pi
scp -r installer superbird@<host-ip>:~/
ssh -t superbird@<host-ip> "sudo python3 ~/installer/rackthing_install.py"

# 2. Car Thing (port 2022 on the host forwards to it)
scp -P 2022 -r installer superbird@<host-ip>:~/
ssh -t -p 2022 superbird@<host-ip> "sudo python3 ~/installer/rackthing_install.py"
```

If port 2022 refuses the connection (Pi on Ethernet, step 1 not run yet), hop through the Pi
instead: `scp -J superbird@<host-ip> -r installer superbird@192.168.7.2:~/`, then
`ssh -J superbird@<host-ip> -t superbird@192.168.7.2 "sudo python3 ~/installer/rackthing_install.py"`.
`192.168.7.2` is the Car Thing's address on its USB link to the Pi.

Then open `http://<host-ip>/` → **Kiosk Sites** tab, put a full URL (starting with `http://` or
`https://`) in each button you want, and **Save**. If the screen viewer at the top of the config
page shows a tall portrait box, set **Screen → Web Viewer Orientation** to **Landscape**.

Other options: `--check` shows what it would do without changing anything, and `--uninstall`
undoes it.

**Kiosk updates:** "Update to Latest" in the Host Maintenance Center replaces the Car Thing's kiosk
files and rewrites the Pi's port forwards. The installer sets up a small service on each device that
puts everything back on its own: the Car Thing checks at every boot (the update reboots it), and the
Pi watches its port forward rules. Skip it with `--no-autofix`, and then re-run the installer on
both devices after each update.

## Security notes

- The host Pi runs Bullseye, which no longer gets security updates. Keep it on a trusted LAN,
  never forward its ports to the internet, and don't add other services to it.
- The kiosk browser runs with its sandbox disabled and ignores certificate errors (that's how the
  image ships). Only point it at sites you trust on your own network.
- The kiosk's setup forwards Chromium DevTools to the LAN (port 9223), which lets anyone on your
  network control the kiosk browser. The installer removes that forward on the host and hides the web
  UI's Browser DevTools link. To keep it: `--keep-devtools` on the host, and **Browser → Show Browser
  DevTools link** on the config page.
- The config page (`http://<host-ip>/`) has no login: anyone on your network can change settings or
  reboot the Car Thing. That's how the kiosk ships. Keep it on a network you trust.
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
