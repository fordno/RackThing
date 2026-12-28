# Changelog

## 1.16.0 (2026-12-27)
- **RackThing boot logo**: the Car Thing shows the RackThing logo while it starts, in place of the kiosk image's
  Home Assistant icon. The installer replaces only the boot picture in the logo partition, after checking it's the
  landscape kiosk's; the original is saved and `--uninstall` puts it back. `--keep-boot-logo` skips it
- Fix: no purple flash when the kiosk starts. Its display setup resets the screen's scaler, and for a moment the
  panel got no picture with the backlight on, so it washed to static and purple. The backlight is now held off
  while that happens (the backlight service honours the hold, for at most 20 seconds), and the picture is black
  when it comes back on
- The installer's own description is up to date with 1.15.0's config page
- The RackThing wordmark uses one font everywhere: Inter ExtraBold, as on the boot logo. The config page carries
  just the wordmark's letters (under 2 KB), so it looks the same on every computer; the README banner is redrawn

## 1.15.0 (2026-12-27)
- **Redesigned config page.** The Car Thing is on the left: a bigger live view of its screen inside a drawing of
  the device, where clicking Buttons 1-5, the knob and the back button presses them. Device actions and logs sit
  below it. Settings are on the right in six tabs (Home & Browser, Kiosk Sites, Status Board, Screen, VNC, Home
  Assistant), with help text under each setting instead of in hover tooltips, and it works on a phone
- **Save bar**: shows how many settings changed and which, with **Discard** and **Save changes**. Saving checks the
  values first and opens the tab with a problem; leaving with unsaved changes asks first
- **Status checks** have a **Name** and an **Address** box each, their type and last result, **+ Add check**
  and a remove button. Unusable entries are marked in amber with the reason (and the fix for `http//`)
- **Top bar**: the status board count (naming what's down), display health and version, or an update link
- **Reload page** (new) reloads whatever the Car Thing is showing. **Reboot** and **Clear browser data** ask first
- One **Home Assistant** tab replaces three and the switch that hid them; it's marked "off" until a token is set
- The config page theme is **Dark** or **Light**. The stock grey **Original** look is gone, and a Car Thing set to
  it is switched to Dark on install
- Brightness shows as a percentage; the knob wheel's order is previewed on Kiosk Sites
- Fix: saving any setting moved a slider value that wasn't on the slider's steps (Screen Brightness 128 became
  130). Values are now kept as saved
- Fix: log lines were put into the logs page as HTML; they're shown as text now

## 1.14.0 (2026-12-27)
- **Tap a tile to open it**: on the status board, a web check's tile (marked ›) opens that site. Button 5 comes back
- **Check boxes that can't be used are flagged**: under the config page's tabs, each skipped Status Board check is
  listed with the reason (nothing after =, a bad port, spaces, or not an address)
- **Update notice**: twice a day the Car Thing asks GitHub for the newest RackThing release, and the config page
  says when there's a newer one, with a link to the install steps. **Home & Browser → Check for RackThing updates**
  turns it off. The config page also shows the installed version

## 1.13.1 (2026-12-27)
- The config page's **Browser** tab is now **Home & Browser**, and the **Home page** choice moved there, right above
  the URL box it can use (now **Home page URL**). The choices are **Status board** and **Custom URL (below)**
- The **Home page URL** box is dimmed and read-only while the status board is the home page

## 1.13.0 (2026-12-27)
- **The status board is the home page** by default: the kiosk starts on it, Button 5 (Home) opens it, and the
  kiosk returns to it when idle. **Home page → Custom URL** brings back the old behaviour
- The home page is left off the knob wheel, since Button 5 already goes there
- If Chromium opens the board before the kiosk's web server is up at boot, it's loaded again a few seconds later
- Saving the Browser URL or Home page on the config page goes to the home page right away
- Fix: the wheel showed a site twice if one box had a trailing slash and another didn't

## 1.12.0 (2026-12-27)
- **Status board** (new Status Board tab): up to 12 checks as `Name = target`. An IP address or hostname is pinged,
  `host:port` checks the port, and an `http(s)://` address checks the page. Shown at `/status` as green and red
  tiles, failures first. Put `status` in any site box to show it. The checks run on the Car Thing in the background
- **Alert banner**: a check that fails 2 times in a row (adjustable) puts a red banner over the page on screen.
  The button next to the knob dismisses it; it returns if that check recovers and fails again. It wakes the screen
  during the night schedule (can be turned off)
- **Display health**: a warning on screen when the Car Thing has under 40 MB of memory free, and a reload when the
  page stops answering for about 20 seconds. Also shown on the status board and the config page
- Patches `mod_webserver.py` too (the status page and its data)

## 1.11.0 (2026-12-26)
- The project is now called **RackThing** (it was carthing-rack-monitor). The installer is
  `installer/rackthing_install.py`
- Upgrading from carthing-rack-monitor works as usual: the installer still recognises its old marker line, and keeps
  the old names for its service files and its saved copy in `/opt/carthing-rack-monitor`

## 1.10.2 (2026-12-26)
- Fix: on the Car Thing, systemd refuses to reload (its kernel reports the size-unlimited `/run` as 0 bytes free),
  so the installer printed four "Failed to reload daemon" errors and, on a fresh install, zram didn't start until a
  reboot. The installer now writes service files only when they change, turns zram on directly when systemd won't
  reload, and explains it in one note instead
- Re-running the installer no longer restarts zram (which pulled everything in swap back into memory)

## 1.10.1 (2026-12-26)
- Fix: the idle timer for returning home used the wall clock, so the date jump when the Car Thing syncs its clock
  after boot could send it home right away. It now uses a clock that never jumps
- Fix: after saving Home Assistant settings, the first button press was swallowed and the second also reached the
  page. The old button listener now lets go of the buttons within a quarter second
- Uninstall also removes the browser cache (`/var/cache/crm-chromium`) and the saved wheel labels
- Settings migration keeps `config.json`'s permissions and the kiosk's own layout
- LICENSE now carries the upstream copyright notice for the kiosk code the installer contains

## 1.10.0 (2026-12-26)
- **Low memory mode** (Browser tab, on by default): Chromium no longer keeps the previous site in memory after a
  switch, runs sites in at most two page processes, and uses its low-end device mode
- **Compressed swap in RAM** (zram, 256 MB by default, `crm-zram.service`): on Home Assistant the Car Thing was
  down to 50 MB free with no swap and the kernel's memory reclaimer at 73% CPU
- Fix (upstream): the kiosk passed `--disable-features` twice, and Chromium only honours the last one; merged
- The backlight script checks the display once a second instead of 5 times (each check starts three programs).
  Patches `setup_backlight.sh` too

## 1.9.0 (2026-12-26)
- Fix (upstream): the buttons and knob also reached the web page as keypresses, so the top buttons typed digits
  into text boxes and the knob press (Enter) could click links, opening a stray window that flashed portrait
  and loaded a whole extra page. The kiosk now claims the button devices exclusively; **Browser → Also send
  buttons to the page** restores the stock behaviour
- Fix (upstream): the button loop paused 0.1 s after every event and queued key releases and sync markers too,
  so a fast knob spin kept moving the wheel after the knob stopped. Events are now handled as they arrive
- Chromium gets a disk cache (**Browser → Browser Cache (MB)**, 64 MB by default; the stock kiosk runs with
  none), so switching back to a site you've visited is quicker. Patches `mod_chromium.py` too

## 1.8.1 (2026-12-26)
- Fix: on a fast knob spin the wheel kept turning on screen after the knob stopped. Frames were sent faster
  than the Car Thing could paint them and queued up in Chromium. Each frame now waits until the screen has
  painted the last one and always jumps to the knob's newest position, so drawing runs at the screen's own
  speed and stops when the knob stops (no clicks are dropped)

## 1.8.0 (2026-12-26)
- **Knob site wheel** replaces Cycle sites: turning the knob shows a wheel of up to 8 sites over the page
  (Buttons 1-4 plus new **Wheel-only site 1-4** fields), pressing the knob opens the highlighted site, Back
  cancels, and it closes by itself after 5 s. Drawn by a background worker, so the buttons never wait on it.
  Labels and icons are learned from each site's page title and icon
- **Button 5 (far right)** is a Home button by default (back to the Browser URL), or can be set to a site;
  the Knob press setting is gone (the knob now picks from the wheel)
- Fix (upstream): on the landscape image, saving **Allow Screen Sleep** or another Screen setting turned the
  screen portrait. The installer sets **Screen Rotation** to Clockwise on landscape images, and the setting
  now says so
- Settings moved over on install: Knob "Cycle sites" becomes "Site wheel"; the old Knob press setting is removed

## 1.7.1 (2026-12-26)
- Fix: spinning the knob with **Cycle sites** froze the kiosk. Each click started a page load and held up the
  button handler, so a fast spin queued up many loads. The knob now counts clicks and loads one site once
  it has rested for 0.6 s, and DevTools commands no longer wait long for Chromium's reply

## 1.7.0 (2026-12-26)
- The web UI's **Browser DevTools** menu link is hidden (the host installer removes its port forward);
  **Browser → Show Browser DevTools link** brings it back

## 1.6.0 (2026-12-26)
- Automatic re-apply after kiosk updates: the installer keeps a copy of itself in `/opt/carthing-rack-monitor`
  and adds `crm-reapply.service` on the Car Thing (checks at every boot, before the kiosk starts) and
  `crm-forwards.path` on the host Pi (re-fixes the port forwards whenever they're rewritten). Remembers
  `--keep-devtools`; `--no-autofix` skips it; `--uninstall` removes it

## 1.5.0 (2026-12-26)
- **Knob press** goes to the home page (the Browser URL) when Home Assistant isn't set up; setting on
  Kiosk Sites (Home page or Nothing)
- **Return to home page** now goes to the Browser URL (the page the kiosk starts on) instead of Button 1

## 1.4.0 (2026-12-26)
- **Return to Button 1** after N quiet minutes (no button presses or page changes), set on Kiosk Sites
- **Knob turn: Cycle sites** steps through the Kiosk Sites (when Home Assistant isn't set up)
- **Night Schedule** on the Screen tab: dim or backlight off between two times; a button press wakes it for
  2 minutes; a restart can't leave the night level on during the day
- Host Pi mode: the installer fixes the port forwards for Ethernet, removes the DevTools LAN forward
  (`--keep-devtools` keeps it), and undoes the old `/repo` patch from 1.0-1.3 (the Car Thing never used it)
- Safety: never replaces a kiosk file it doesn't recognise (such as after a kiosk update to a newer
  version; `--force` overrides), and compiles every patched file before replacing any
- Fix: the back button could close the kiosk's own tab if a link opened a new tab on the same site; the
  kiosk tab is now tracked by its id
- Fix: button presses and the new timer can't drive the browser at the same time

## 1.3.1 (2026-12-26)
- Fix: Screen Brightness at the top of the slider (256) turned the screen off, an upstream off-by-one
  (256 becomes backlight value 0, which means off). The slider now tops out at 255 (brightest), and the
  installer fixes a saved 256

## 1.3.0 (2026-12-26)
- Light theme, with a **Light mode** switch at the top right of every web UI page (each browser remembers
  its choice); **Config Page Theme** now offers Dark, Light or Original as the default

## 1.2.0 (2026-12-26)
- Dark theme for the web UI (config page, logs, DevTools page), with a **Config Page Theme** setting
  on the Screen tab to go back to the original look
- Tabs size to their names, so **Home Assistant Buttons** no longer wraps onto two lines
- **HomeAssistant** tab renamed **Home Assistant**

## 1.1.0 (2026-12-26)
- **Site Buttons** tab renamed **Kiosk Sites** and moved right after Browser; the original **Side Buttons**
  tab renamed **Home Assistant Buttons**
- **Show Home Assistant settings** switch under the config tabs hides the Home Assistant, Knob and
  Home Assistant Buttons tabs (on by default only when a Home Assistant token is set)

## 1.0.0 (2026-12-26)
- One installer (`installer/crm_install.py`) replaces the six 0.1 patch scripts
- Config page: new **Kiosk Sites** tab (Button 1-4, Button 5/m, button-next-to-knob action) and a
  **Web Viewer Orientation** setting on the Screen tab
- Back button uses DevTools for history too, so xdotool is no longer needed
- DevTools port is read from the kiosk's own Chromium settings, and the current site starts from the
  configured URL after a restart
- Home Assistant keeps working when configured: knob light control and per-button scenes as before
- Patches start from the checked original file every time; safe to re-run; `--check` and `--uninstall`
- Car Thing: site URLs typed into the Home Assistant boxes move to the new fields automatically
- Button simulator shows each button's site on hover

## 0.1.0 (2026-12-26): current working state
- Faceplate: 1U, 6-pocket magnet grid (12 magnets), Pi Zero 2 W posts with heat-set inserts, USB-C pass-through
- Patches 01-06: top buttons switch sites in the kiosk tab, smarter back button, HA optional, knob unassigned,
  landscape web viewer
- Docs: flashing (ThingLabs superbird-tool), Pi Zero 2 W Bullseye host setup, Waveshare HAT, troubleshooting
