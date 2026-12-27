# Installer

Run `rackthing_install.py` on both devices; it works out which one it's on.
See the main [README](../README.md#install) for how to copy and run it.

- **Car Thing:** changes six files of [superbird-debian-kiosk](https://github.com/bishopdynamics/superbird-debian-kiosk)
  **v2.0 / v2.0.1** (`config_schema.py`, `page_renderer.py`, `mod_buttons.py`, `mod_chromium.py`, `mod_webserver.py`,
  `setup_backlight.sh`), adds a compressed swap service, sets the boot logo, and restarts the kiosk.
- **Host Pi:** edits `/etc/iptables/rules.v4` (backup in `rules.v4.crm-backup`):
  - The kiosk's setup forwards ports only from `wlan0`, so on Ethernet the web UI and port 2022
    refuse connections. Each forward is changed to "any interface except the Car Thing's USB link".
  - The LAN forward to Chromium DevTools (9223) is removed unless you pass `--keep-devtools`.
  - Patched files an older version (1.0-1.3) left in `/repo` are restored. The Car Thing never
    uses that copy.

## What it adds

| Where | Change |
|---|---|
| Config page | Redrawn by RackThing. On the left, the Car Thing: its live screen inside a drawing of the device (click Buttons 1-5, the knob and the back button to press them, or use Left, Press knob, Right and Back below it), then **Device** actions and **Logs**. On the right, the settings in tabs: **Home & Browser**, **Kiosk Sites**, **Status Board**, **Screen**, **VNC** and **Home Assistant**, with help text under each setting. Settings that only apply in another mode are dimmed (for example the home page address while the status board is home). Works on a phone (one column). Same field names and the same save as the stock page, so settings carry over |
| Config page, saving | A bar at the bottom shows how many settings changed and which, with **Discard** and **Save changes**. Saving checks the values first and opens the tab with a problem. Leaving the page with unsaved changes asks first |
| Config page, top bar | The status board count (naming what's down), the display's health and the RackThing version, or an **Update** link when GitHub has a newer release (turn off with **Home & Browser → Check for RackThing updates**). A **Status board** link, and a **Light/Dark** button remembered per browser |
| Config page, **Device** card | **Reload page** (new: reloads whatever the Car Thing shows), **Restart kiosk**, **Clear browser data** (asks first), **Host maintenance** (the Pi's Cockpit), and **Reboot** (asks first; the stock page rebooted with no question) |
| Config page, **Kiosk Sites** tab | **Button 1-4** and **Button 5**: a full URL each, next to a small drawing showing which button it is. **Back button**: Browser back or Home Assistant scene. A preview of the knob wheel's order |
| Config page, **Status Board** tab | Up to 12 checks, each with a **Name** and an **Address** (see [Status board](#status-board)), its type and its last result, with **+ Add check** and a remove button. A check that can't be used is marked in amber with the reason and, for a mistyped `http//`, the fix. Then **Alert banner**, **Alert after**, **Alerts wake the screen at night**, **Display health warnings** and **Check every** |
| Config page, **Screen** tab | **Live screen shape**: Auto (follows Rotation), Landscape or Portrait. **Default theme**: Dark or Light (the stock grey look is gone; a Car Thing set to it is switched to Dark on install) |
| Config page, **Home Assistant** tab | One tab for the connection, the knob's light and the button scenes (the stock page had three), marked "off" until a token is set |
| Config page, sliders | A saved value that isn't on the slider's steps stays as it is. On the stock page, saving any setting quietly moved Screen Brightness 128 to 130 |
| Logs pages | The new look, with links to every log and back to Settings. Log lines are shown as text: the stock page put them into the page as HTML |
| Top buttons | Load that button's site in the kiosk tab, fullscreen. A button with no site uses its Home Assistant setting (Home Assistant Buttons tab), as before |
| Button next to knob | Browser back: closes an extra tab if a link opened one, otherwise goes back one page |
| Knob | Home Assistant light control if Home Assistant is set up. Otherwise **Turning the knob** on Kiosk Sites: **Site wheel** (default) or Nothing |
| Site wheel | Turn: a wheel of up to 8 sites appears over the page (Buttons 1-4, then **Wheel-only site 1-4**) and the highlight moves. Press: open the highlighted site (or open the wheel if it's closed). Back, a top button, or 5 seconds without input: close it. Labels and icons come from each site's page title and icon, remembered in `/etc/kiosk/crm_sites.json` once the site has been shown |
| Home page | The status board by default: the kiosk starts on it, Button 5 (Home) opens it, and it's where the kiosk returns when idle. **Home & Browser → Home page → A web address** uses the **Home page address** instead. Whichever it is, it's left off the knob wheel, since Button 5 already goes there |
| Status board | A page of green and red tiles at `/status` on the kiosk: failures first, each with its result ("ping · 2 ms", "no reply · down 4 min"). It refreshes every 5 seconds. Tap a web check's tile (marked ›) to open that site; Button 5 brings you back. Put `status` in any site box to also show it on a button or the wheel |
| Alert banner | When a check fails 2 times in a row (adjustable), a red banner shows at the top of whatever page is on screen, naming what's down and for how long. The button next to the knob dismisses it; it comes back if that check recovers and fails again. During the night schedule it brings the screen back to normal brightness until dismissed or fixed |
| Display health | Every 5 seconds: if the Car Thing has had less than 40 MB of memory free for 15 seconds, a small amber note shows in the bottom corner. If the page hasn't answered for about 20 seconds (hung or crashed), it's reloaded and the note says so for a minute. Also shown on the status board and the config page |
| Kiosk Sites, **Button 5** | **Home page** (default): back to the home page. Or **A site**: the Button 5 site |
| Kiosk Sites, **Return to the home page after** | Minutes (0 = off): back to the home page. Counts from the last button press or page change, so it doesn't interrupt someone using the touchscreen |
| Screen, **Night schedule** | **At night**: Off, Dim or Backlight off, between the **From** and **to** times (24-hour HH:MM; can cross midnight). **Night brightness** for Dim. Any button press brightens the screen for 2 minutes |
| Buttons and knob | Claimed by the kiosk (exclusive access), so they no longer also reach the page as keypresses: the stock kiosk let the top buttons type digits into text boxes and the knob press click links. **Home & Browser → Also send buttons to the page** brings the stock behaviour back |
| Button handling | Events are handled as fast as they arrive. The stock loop paused 0.1 s after every event and also queued key releases and sync markers, so a fast knob spin built up a backlog that kept going after the knob stopped |
| Home & Browser, **Browser cache** | 64 MB by default in `/var/cache/crm-chromium` (the stock kiosk runs Chromium with no disk cache, so every site switch downloads everything again). 0 turns it off. Takes effect when the kiosk restarts |
| Home & Browser, **Low memory mode** | On by default. Chromium stops keeping the previous site in memory after a switch (Back reloads it), runs sites in at most two page processes instead of one per site, and uses its low-end device mode. Also fixes a stock bug: the kiosk passed `--disable-features` twice and Chromium only honours the last one |
| Home & Browser, **Compressed swap in RAM** | 256 by default: `crm-zram.service` sets up zram, so memory pressure squeezes pages in RAM instead of thrashing the storage (on Home Assistant the stock kiosk dropped to 50 MB free with the kernel's memory reclaimer at 73% CPU). 0 turns it off. Takes effect after a reboot |
| Boot logo | The RackThing logo while the Car Thing starts, in place of the kiosk image's Home Assistant icon (picture below). The installer finds the logo partition (the one starting `AML_RES!`) and replaces only the boot picture, after checking it's the landscape kiosk's 480×800 one; anything else is left alone. The original picture is saved in `/opt/carthing-rack-monitor`, and `--uninstall` puts it back. Kiosk updates don't touch it. `--keep-boot-logo` skips this |
| Backlight script | Checks the display state once a second instead of 5 times (each check starts three programs); wake-up after screen sleep can take up to a second |
| Screen, **Rotation** | Hint added: on the landscape image choose Clockwise. On install, a landscape image with Rotation still on None is switched to Clockwise, because the kiosk rewrites its X config from this setting whenever a Screen setting is saved, and None turns the screen portrait |
| Screen, **Brightness** | Shown as a percentage. Tops out at 255 (100%): the stock 256 means "off" to the backlight |
| Home Assistant | Skipped when no token is set, so the buttons still start |
| Buttons on the config page's Car Thing | Hover one to see which site it loads |
| Browser DevTools page | Its link is hidden, since the host installer removes its port forward. **Home & Browser → Show the Browser DevTools link** adds it under Logs (it also needs the host installer's `--keep-devtools`) |

The boot logo, on the Car Thing's 800×480 screen:

![RackThing boot logo](../docs/images/boot-logo.png)

The browser is controlled through Chromium's DevTools port on the Car Thing (127.0.0.1:9222)
using only the Python standard library, so nothing else needs installing.

## Status board

Each check on the Status Board tab has a **Name** and an **Address** (saved as `Name = target`). The kind of check comes from the address:

| Address | Check | Example |
|---|---|---|
| IP address or hostname | Ping (one packet, 2 s timeout) | `mini-01 = 10.0.0.21` |
| `host:port` | The port accepts a connection | `k3s API = 10.0.0.21:6443` |
| `http://` or `https://` address | The page answers. A login page (401 or 403) counts as up; a 5xx error or no answer is down. Certificates aren't checked, since homelab ones are often self-signed | `Grafana = http://grafana.lan:3000` |

Leave the name empty and the address becomes the name. A check that can't be used is skipped, and the
Status Board tab marks it in amber with the reason (for example, a port above 65535). The checks run on the Car Thing, in the
background, so they never slow down the buttons. The Pi doesn't need anything new.

The status page and its data (`/status.json`) are served by the kiosk's web server, the same one
as the config page, so anyone on your network can see them, as with the config page.

## How it patches safely

- Every patch starts from the **original upstream file**, checked by SHA-256. It looks for the
  original in the current file, in its own saved copy (`*.crm-stock`), in older backups
  (`.orig`, `.bak`, ...), and in a `/repo` git checkout. If none match, it stops
  without writing anything.
- It only replaces a file that is the original, its own earlier version, or what the 0.1 patch
  scripts made. Anything else (for example a newer kiosk version) is left alone; `--force` overrides.
- All patched files are compiled first. If any fails, none are replaced.
- Running it again is safe. Running a newer version replaces the older one.
- On the Car Thing it also moves any site URLs you had typed into the Home Assistant button boxes
  over to the new Kiosk Sites fields (your old settings are kept in
  `/etc/kiosk/config.json.crm-backup`), then restarts the kiosk.

## Options

```
sudo python3 rackthing_install.py                  install or update
sudo python3 rackthing_install.py --check          show what would change, change nothing
sudo python3 rackthing_install.py --uninstall      undo (original kiosk files / original port forwards)
sudo python3 rackthing_install.py --keep-devtools  host: keep the DevTools forward (port 9223)
sudo python3 rackthing_install.py --force          Car Thing: replace kiosk files something else changed
sudo python3 rackthing_install.py --no-autofix     don't set up the automatic re-apply service
sudo python3 rackthing_install.py --keep-boot-logo Car Thing: leave the boot logo as it is
sudo python3 rackthing_install.py --target DIR     patch a scripts folder somewhere else
```

## Kiosk updates

The Host Maintenance Center's **Update to Latest** runs the kiosk's own installers on both devices:

- The Car Thing's `/scripts` folder is deleted and copied fresh, so this installer's changes are gone.
- The host's setup runs again and writes the port forwards back to `wlan0` only, DevTools included.

The installer handles this on its own unless you pass `--no-autofix`. It keeps a copy of itself in
`/opt/carthing-rack-monitor` (outside the folders the update replaces) and adds:

| Device | Service | When it runs |
|---|---|---|
| Car Thing | `crm-reapply.service` | Every boot, before the kiosk starts. The update reboots the Car Thing, so the changes are back before the kiosk loads. If they're already in place it does nothing |
| Host Pi | `crm-forwards.path` + `crm-forwards.service` | Whenever `/etc/iptables/rules.v4` changes (the update rewrites it), and at boot. Remembers `--keep-devtools` |

Your settings are kept in `/etc/kiosk/config.json`, so sites and options come back as they were.
If the update brought a kiosk version newer than 2.0.1, the Car Thing service refuses rather than
mixing versions; the kiosk then runs stock until this project supports the new version.
Check what it did with `journalctl -u crm-reapply` (Car Thing) or `journalctl -u crm-forwards` (Pi).
`--uninstall` removes the services and the saved copy.
