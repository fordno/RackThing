<p align="center"><img src="docs/images/social-preview.png" alt="RackThing: a Car Thing as a touchscreen status display for a 10-inch homelab rack" width="100%"></p>

Turn a discontinued **Spotify Car Thing** into a touchscreen status display for a 10" homelab rack.

The Car Thing runs a fullscreen Chromium kiosk, holds onto a 1U faceplate with magnets, and is
hosted by a **Raspberry Pi Zero 2 W** mounted behind the panel. Add a **Waveshare Ethernet/USB HUB HAT (B)**
to run it wired from the rack switch, or leave it off and use Wi-Fi.

> **Status:** working personal project (see the [changelog](CHANGELOG.md)). Provided as-is, with no support promised.

## Features

RackThing's installer adds these to the [superbird-debian-kiosk](https://github.com/bishopdynamics/superbird-debian-kiosk) image:

- **Kiosk Sites:** give each top button a site to show fullscreen
- **Knob wheel:** turn the knob to pick from up to 8 sites, press it to open one
- **Status board as the home page:** the kiosk starts on it and Button 5 goes back to it (or pick your own home page)
- **Rack display extras:** return to the home page when nobody's used it for a while, and a night
  schedule that dims the screen or turns it off
- **Low memory mode:** compressed swap and leaner browser settings, so heavy dashboards like
  Home Assistant stay usable on the Car Thing's 490 MB
- **Buttons stay out of the page:** they no longer type digits into text boxes or click links
- **Ethernet or Wi-Fi:** fixes the host Pi's port forwards, which only worked over Wi-Fi
- **Status board:** up to 12 hosts or services (ping, port or web page), shown as big green and red tiles.
  Tap a web service's tile to open it
- **Alert banner:** when something goes down, a red banner over whatever's on screen. It wakes the
  screen at night, and the back button dismisses it
- **Display health:** a warning if the Car Thing runs low on memory, and an automatic reload if the
  page stops responding
- **RackThing boot logo** on the Car Thing's start-up screen, in place of the kiosk image's Home Assistant icon
- **A redesigned config page:** the Car Thing on the left with a live view of its screen (click its buttons
  and knob to press them), settings on the right with help under each one, and a save bar that shows what
  you've changed. Dark and light themes, and it works on a phone

It also fixes several bugs in the stock kiosk. Full list: [installer/README.md](installer/README.md#what-it-adds).

The status board on the Car Thing's screen, and the alert banner when a check fails (renders from the real
code, with example hosts):

| Status board | Alert banner |
|---|---|
| ![Status board: ten green tiles for hosts and services](docs/images/status-board.png) | ![Red alert banner reading "NAS is down" over the status board](docs/images/alert-banner.png) |

The config page, in its dark and light themes:

| Dark (Status Board tab) | Light (Home & Browser tab) |
|---|---|
| ![Config page, dark theme, Status Board tab](docs/images/config-dark.png) | ![Config page, light theme, Home & Browser tab](docs/images/config-light.png) |

The knob wheel, drawn over whatever page is showing:

![Knob site wheel](docs/images/knob-wheel.png)

## Setup at a glance

1. **Print the faceplate** and fit the magnets and heat-set inserts: [The faceplate](#the-faceplate)
2. **Flash the Car Thing** with the kiosk image (back it up first): [docs/flashing.md](docs/flashing.md)
3. **Set up the Pi Zero 2 W** as the Car Thing's host: [docs/host-setup.md](docs/host-setup.md)
4. **Run the installer** on the Pi and the Car Thing: [Install](#install)

## What you need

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

**Tools:** a soldering iron for the inserts, ideally with an M2.5 heat-set tip (about 230 °C in PLA+),
and a Linux x86_64 computer for flashing the Car Thing.

## The faceplate

The print files (STEP, STL and a Bambu print profile) are on:

- **Printables:** _link coming soon_ <!-- PRINTABLES_LINK -->
- **MakerWorld:** _link coming soon_ <!-- MAKERWORLD_LINK -->

**Specs**

- 1U panel, 254 x 43.7 x 4 mm, slotted rack holes on standard 10" spacing
- Magnet grid: 6 pockets (10.1 mm), 3 x 2, two 10 x 2.6 mm magnets stacked per pocket
- Pi posts: 4x 7 mm OD, 10 mm tall, 3.2 mm holes for heat-set inserts, 58 x 23 mm pattern
- USB-C cable pass-through
- The Car Thing (64 mm tall) overhangs the 1U panel by about 10 mm above and below on purpose.
  Mount it in the **top U**, with at least **0.5U free below it** (a 0.5U patch panel or blank).

Printed in eSUN PLA+ on a Bambu P1S: 0.2 mm layers, 2 walls, 15% gyroid, auto supports from the
build plate only, front face down. About 38 g and 1 h 15 min.

## Install

Before you start, you need:

1. The Car Thing flashed with superbird-debian-kiosk **v2.0**: [docs/flashing.md](docs/flashing.md)
2. The host Pi set up and the Car Thing plugged into it: [docs/host-setup.md](docs/host-setup.md)

The same installer runs on both devices and works out which one it's on:

- **Host Pi:** fixes the port forwards so the config page and Car Thing SSH also work over Ethernet
  (the kiosk's own setup only forwards Wi-Fi), and removes the LAN forward to Chromium DevTools
  (port 9223; keep it with `--keep-devtools`).
- **Car Thing:** adds the features and restarts the kiosk.

SSH into the Pi (`ssh superbird@<host-ip>`) and run:

```bash
# download the installer
curl -fsSLO https://raw.githubusercontent.com/fordno/RackThing/main/installer/rackthing_install.py

# 1. host Pi
sudo python3 rackthing_install.py

# 2. Car Thing, over its USB link (192.168.7.2 is its address as seen from the Pi)
scp rackthing_install.py superbird@192.168.7.2:~/
ssh -t superbird@192.168.7.2 "sudo python3 ~/rackthing_install.py"
```

Then open `http://<host-ip>/` and set it up:

1. **Status Board** tab: add the hosts to watch. The board is the home page, so it shows at
   start-up and on Button 5.
2. **Kiosk Sites** tab: put a full URL (starting with `http://` or `https://`) in each button you
   want, and **Save changes**.
3. If the live screen on the config page shows a tall portrait screen, set
   **Screen → Live screen shape** to **Landscape**.

<details>
<summary>Installing from your computer instead</summary>

Download this repo (**Code → Download ZIP**), extract it, and from inside that folder run:

```bash
# 1. host Pi
scp -r installer superbird@<host-ip>:~/
ssh -t superbird@<host-ip> "sudo python3 ~/installer/rackthing_install.py"

# 2. Car Thing (port 2022 on the host forwards to it)
scp -P 2022 -r installer superbird@<host-ip>:~/
ssh -t -p 2022 superbird@<host-ip> "sudo python3 ~/installer/rackthing_install.py"
```

If port 2022 refuses the connection (Pi on Ethernet and step 1 not run yet), hop through the Pi:
`scp -J superbird@<host-ip> -r installer superbird@192.168.7.2:~/`, then
`ssh -J superbird@<host-ip> -t superbird@192.168.7.2 "sudo python3 ~/installer/rackthing_install.py"`.

</details>

**Updating RackThing:** run the same commands again with the new installer. The config page tells you
when there's a new release (**Home & Browser → Check for RackThing updates** turns that off).

**Other options:** `--check` shows what it would do without changing anything, and `--uninstall`
undoes it. All options: [installer/README.md](installer/README.md#options).

## Kiosk updates

"Update to Latest" in the Host Maintenance Center replaces the Car Thing's kiosk files and rewrites
the Pi's port forwards. The installer sets up a small service on each device that puts everything
back on its own: the Car Thing checks at every boot (the update reboots it), and the Pi watches its
port forward rules. Skip it with `--no-autofix`, and then re-run the installer on both devices after
each update.

## Security notes

- The host Pi runs Bullseye, which no longer gets security updates. Keep it on a trusted LAN,
  never forward its ports to the internet, and don't add other services to it.
- The kiosk browser runs with its sandbox disabled and ignores certificate errors (that's how the
  image ships). Only point it at sites you trust on your own network.
- The kiosk's setup forwards Chromium DevTools to the LAN (port 9223), which lets anyone on your
  network control the kiosk browser. The installer removes that forward on the host and hides the
  config page's Browser DevTools link. To keep it: `--keep-devtools` on the host, and
  **Home & Browser → Show the Browser DevTools link** on the config page.
- The config page (`http://<host-ip>/`) has no login: anyone on your network can change settings or
  reboot the Car Thing. That's how the kiosk ships. Keep it on a network you trust.
- Change the default `superbird` passwords: Car Thing SSH and VNC.

## What's in this repo

| Folder | Contents |
|---|---|
| [`installer/`](installer/) | The installer, and the full list of what it changes |
| [`docs/flashing.md`](docs/flashing.md) | Backing up and flashing the Car Thing with the kiosk image |
| [`docs/host-setup.md`](docs/host-setup.md) | Setting up the Pi Zero 2 W host (Bullseye), Wi-Fi, Ethernet HAT |
| [`docs/troubleshooting.md`](docs/troubleshooting.md) | Every problem hit along the way and its fix |
| [`tests/`](tests/) | Installer and kiosk tests against the real upstream kiosk code |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | Branches (`main` is the latest release, `staging` is testing), versions, running the tests |

## Credits and license

- Kiosk image and host scripts: [bishopdynamics/superbird-debian-kiosk](https://github.com/bishopdynamics/superbird-debian-kiosk) (MIT)
- Flashing tool: [ThingLabsOSS/superbird-tool](https://github.com/thinglabsoss/superbird-tool), fork of bishopdynamics/superbird-tool
- Scripts and docs in this repo: MIT (see [`LICENSE`](LICENSE))
- Faceplate design (on Printables and MakerWorld): CC BY-NC 4.0, an original design by fordno
- Wordmark font: [Inter](https://github.com/rsms/inter) ExtraBold, SIL Open Font License 1.1 (the config page carries only the wordmark's letters)

**How this was made:** The faceplate is my own design in Fusion 360. The installer and
documentation were written with help from Claude (Anthropic) and tested by me on the actual
hardware. Every fix in `docs/troubleshooting.md` comes from a real problem I hit during the build.

Not affiliated with or endorsed by Spotify. "Spotify" and "Car Thing" are trademarks of Spotify AB.
Back up your Car Thing before flashing it.
