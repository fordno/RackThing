# Backing up and flashing the Car Thing

Flash from a **Linux x86_64** machine. superbird-tool's own docs call Windows support difficult.

## 1. Install superbird-tool (ThingLabs fork)

The original bishopdynamics superbird-tool (v0.1.0) timed out on the first storage read during
`--dump_device`. The ThingLabs fork worked, and it adds safer transfer options.

```bash
sudo apt install -y git python3-venv libusb-1.0-0 tmux
git clone https://github.com/thinglabsoss/superbird-tool.git superbird-tool-tl
cd superbird-tool-tl
python3 -m venv .venv
. .venv/bin/activate
pip install git+https://github.com/superna9999/pyamlboot pyusb
```

Run long jobs inside `tmux new -s carthing` so a dropped SSH session doesn't kill them. If the machine
has sleep, power-off or idle automation, turn it off first. Losing power mid-flash is the worst time.

## 2. Enter USB burn mode

1. Unplug the Car Thing.
2. Hold **buttons 1 and 4** (the leftmost and rightmost of the four top buttons) and plug it in.
   Plug it **directly into a USB 2.0 port** on the back of the machine, with no hub.
3. Run:

```bash
sudo .venv/bin/python superbird_tool.py --find_device
sudo .venv/bin/python superbird_tool.py --burn_mode
```

If `--burn_mode` fails with `USBError: [Errno 5] Input/Output Error`, change USB port and/or cable
(USB 3 ports were the problem here), replug with 1 + 4 held, and run `--burn_mode` again.
If it says the device isn't in the correct mode, replug and run `--burn_mode` straight away, without
`--find_device` first.

## 3. Back up

```bash
sudo .venv/bin/python superbird_tool.py --dump_device ~/carthing-backup
```

- Needs about 5 GB free.
- The **`data` partition (about 2.19 GB) failed** with the fork's default fast transfer. The size is
  over 2 GiB, which may be the cause. Every partition needed to boot or restore stock was dumped fine.
  For a complete dump including `data`, run again into a new folder with `--legacy_transfer`
  (about 2 hours).
- Then `sudo chown -R $USER: ~/carthing-backup` and copy it off the machine.

## 4. Flash the kiosk image

Download the **v2.0 landscape** image from
[superbird-debian-kiosk releases](https://github.com/bishopdynamics/superbird-debian-kiosk/releases)
(v2.0.1 has no images) and extract it. It should contain `data.ext4` and `settings.ext4` plus the boot
partitions.

Replug with 1 + 4 held, then:

```bash
sudo .venv/bin/python superbird_tool.py --burn_mode
sudo .venv/bin/python superbird_tool.py --restore_device ~/debian_bullseye_arm64_v2.0.0-<hash>_landscape_2025-09-29 --legacy_transfer
```

If it times out partway through `data` (it did here, at 72%):

```bash
echo -1 | sudo tee /sys/module/usbcore/parameters/autosuspend   # turn off USB autosuspend until reboot
# replug with 1 + 4 held
sudo .venv/bin/python superbird_tool.py --burn_mode
sudo .venv/bin/python superbird_tool.py --restore_partition data <image-folder>/data.ext4 --slow_burn
```

If that still times out, use `--slower_burn`. A failed restore is not a brick: the Car Thing can
always re-enter USB mode with buttons 1 + 4.

When it finishes, unplug the Car Thing. It needs the host Pi to boot fully into the kiosk.
