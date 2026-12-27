# Troubleshooting

## Flashing

| Symptom | Fix |
|---|---|
| `--burn_mode`: "Device is not booted to the correct mode" right after `--find_device` | Replug with buttons 1 + 4 held and run `--burn_mode` straight away |
| `--burn_mode`: `USBError: [Errno 5] Input/Output Error` after the first AMLC block | Different USB port (USB 2.0, rear, no hub) and/or a different data cable |
| `--dump_device`: "Bulkcmd failed: amlmmc read bootloader ... timed out" | Original tool v0.1.0. Switch to the ThingLabs fork |
| `--dump_device` fails only on `data` (`upload store data normal 0x889ea000`) | That partition is over 2 GiB. Dump it with `--legacy_transfer`, or skip it (it's user data) |
| `--restore_device` times out partway through `data` | Turn off USB autosuspend, then `--restore_partition data ... --slow_burn` (or `--slower_burn`) |

## Getting into a Pi with no Wi-Fi

Use the Zero as a USB network gadget:

1. Add `dtoverlay=dwc2` as the last line of `config.txt`, under the final `[all]`.
2. Add ` modules-load=dwc2,g_ether` after `rootwait` in `cmdline.txt`, keeping it all on one line.
3. Connect the Pi's **inner USB port** to a computer.

**Windows 11** may bind it as a COM port ("USB Serial Device") instead of a network adapter.
A **Linux** machine is easier:

```bash
ip -br link                          # a new usb0 / enx... interface appears
sudo ip link set usb0 up
ping -6 -c3 ff02::1%usb0             # the address that isn't your own is the Pi
ssh superbird@fe80::<pi-address>%usb0
```

**Remove both edits** before running `prep_host.sh`. The kiosk needs that port in host mode.

## Kiosk and web UI

| Symptom | Fix |
|---|---|
| The config page's live screen shows the landscape picture inside a tall portrait screen | Config page → **Screen** → **Live screen shape** → Landscape (needs the installer) |
| `journalctl -u kiosk` shows nothing | Use `sudo`. The service also clears its logs every time it starts |
| Screen goes dark with Screen Brightness all the way up | Upstream bug: 256 means off. Fixed by the installer (1.3.1+); without it, use 252 or lower |
| Clock is several hours off | `sudo timedatectl set-timezone <Your/Zone>` on the Car Thing |
| Site button does nothing | Check the Kiosk log for "Could not switch kiosk". Close the web UI's Browser DevTools page |
| Back button doesn't return from a link that opened a new tab | Run the installer; check **Button next to knob** is set to Browser back |
| Installer says "no original v2.0 copy found" | The kiosk files aren't v2.0, or were edited by hand with no backup. On the host: `sudo git -C /repo checkout files/data/scripts` restores the originals |

## Host Pi

| Symptom | Fix |
|---|---|
| `apt` 404s from `security.debian.org` | See [host setup step 4](host-setup.md#4-fix-apt-bullseye-is-out-of-support) |
| Wi-Fi never connects | rfkill soft block. See [host setup step 3](host-setup.md#3-if-wi-fi-never-connects) |
| HAT on, but no `eth0` and the Car Thing link is gone too | Something is in the Pi's micro USB data port (unplug it), or the pogo pins aren't contacting (screws snug, boards aligned). Reboot after fixing |
| On Ethernet: web UI (`http://<host-ip>/`) and `ssh -p 2022` refused, but `:9090` works | The forwards only match `wlan0`. Run the installer on the Pi, or see [host setup step 7](host-setup.md#7-wired-ethernet-with-the-waveshare-hat) |
| Site buttons and the theme are gone after "Update to Latest" | The auto re-apply service puts them back at the next boot. Check `journalctl -u crm-reapply` on the Car Thing; if it says the kiosk version is newer than 2.0.1, this project doesn't support it yet. Installed with `--no-autofix`? Run the installer on both again |
| Installer: "changed by something else (a kiosk update to a newer version?)" | The kiosk files aren't 2.0/2.0.1 anymore, or were hand-edited. `--force` replaces them with the patched 2.0 files (only if you're sure they're 2.0) |
| Browser DevTools link is missing, or its page is blank | The installer hides the link and removes the LAN forward. Run the Pi installer with `--keep-devtools`, then turn on **Home & Browser → Show the Browser DevTools link** |
| Screen turns portrait after saving Allow Screen Sleep (or another Screen setting) | Upstream: the landscape image's rotation lives in its X config, which the kiosk rewrites from **Screen Rotation**. Set **Screen Rotation: Clockwise** and save. The installer (1.8+) does this on install |
| Top buttons type digits into text boxes on a page, or the knob press clicks things on the page | Stock kiosk behaviour: the buttons also reach the page as keys. Fixed by the installer (1.9+); check **Home & Browser → Also send buttons to the page** is off and restart the kiosk |
| Heavy sites (Home Assistant) make the whole Car Thing lag | It's running out of memory: check with `free -m` (available near 50 MB, `kswapd0` busy in `top`). **Low memory mode** and **Compressed swap in RAM** (1.10+) help; a lighter dashboard made for the small screen helps more |
| Switching sites is slow | Pages load on a slow CPU with software screen rotation. **Home & Browser → Browser Cache (MB)** (1.9+) keeps pages you've visited, so the second visit is quicker |
| Knob wheel shows hostnames instead of names | Names and icons are learned once each site has been on screen; open each site once |
| Screen stays dim during the day | Check the **Night schedule** times on the Screen tab (24-hour HH:MM). Press a button to brighten it for 2 minutes |
| `eth0` shows `NO-CARRIER` | Cable or switch port. Check the link lights and that the switch is powered and uplinked |
| The Pi shows up twice on the network | Wi-Fi and Ethernet both got addresses. Move the IP reservation to the HAT's MAC and turn off Wi-Fi |

## Status board

| Symptom | Fix |
|---|---|
| Every ping check is down, but the hosts are up | The Car Thing reaches your network through the Pi. Check that the Car Thing can load your other sites; if it can't, the Pi's forwarding is the problem, not the checks |
| A web check is down with "no response", but the page opens on your PC | The Car Thing can't resolve the name or reach it. Try the IP address in the check, like `http://10.0.0.21:3000` |
| A check you typed doesn't appear | The address isn't a hostname, IP address, `host:port` or `http(s)://` address, so it's skipped. The Status Board tab marks it in amber and says why |
| The config page looks like the old grey page, or half-styled, after an update | The browser kept the old style sheet. Press Ctrl+F5 (Cmd+Shift+R on a Mac) |
| The banner keeps coming back | It returns each time a check recovers and fails again. A host that drops in and out needs fixing, or raise **Alert after** |
