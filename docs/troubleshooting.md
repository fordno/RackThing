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
| Web UI screen viewer shows the landscape screen inside a tall portrait box | Apply `patches/06_landscape_viewer.sh` |
| `journalctl -u kiosk` shows nothing | Use `sudo`. The service also clears its logs every time it starts |
| Clock is several hours off | `sudo timedatectl set-timezone <Your/Zone>` on the Car Thing |
| A site button opens a normal browser window with tabs and an address bar | You have the older patch that opened a new tab. Apply `04_site_buttons_navigate.py` |
| Site button does nothing | Check the Kiosk log for "Could not switch kiosk". Close the web UI's Browser DevTools page |
| Back button doesn't return from a link that opened a new tab | Apply `02_back_button_tabs.py` |

## Host Pi

| Symptom | Fix |
|---|---|
| `apt` 404s from `security.debian.org` | See [host setup step 4](host-setup.md#4-fix-apt-bullseye-is-out-of-support) |
| Wi-Fi never connects | rfkill soft block. See [host setup step 3](host-setup.md#3-if-wi-fi-never-connects) |
| HAT on, but no `eth0` and the Car Thing link is gone too | Something is in the Pi's micro USB data port (unplug it), or the pogo pins aren't contacting (screws snug, boards aligned). Reboot after fixing |
| `eth0` shows `NO-CARRIER` | Cable or switch port. Check the link lights and that the switch is powered and uplinked |
| The Pi shows up twice on the network | Wi-Fi and Ethernet both got addresses. Move the IP reservation to the HAT's MAC and turn off Wi-Fi |
