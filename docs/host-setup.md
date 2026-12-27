# Pi Zero 2 W host setup

superbird-debian-kiosk v2's host scripts only support a **Raspberry Pi Zero 2 W** running
**Raspberry Pi OS Lite (Legacy, 64-bit), Bullseye**, with the username **`superbird`**.

## 1. Get the right OS

Recent Raspberry Pi Imager versions list **Bookworm** as "Legacy", which is the wrong release.
Download Bullseye Lite yourself from:

`https://downloads.raspberrypi.com/raspios_oldstable_lite_arm64/images/`

The last Bullseye build is in `raspios_oldstable_lite_arm64-2025-05-06/`:
`2025-05-06-raspios-bullseye-arm64-lite.img.xz`. Check that the file name says **bullseye**.

In Imager: Device **Raspberry Pi Zero 2 W** → OS **Use Custom** → pick the `.img.xz`.

## 2. First-boot settings

Use Imager's OS customization if it offers it: username `superbird`, your own password, hostname,
Wi-Fi, SSH on, timezone.

If it doesn't offer customization, add these files to the **bootfs** partition (turn on file
extensions in Windows so they don't end in `.txt` by accident):

- `ssh`: an empty file, which turns on SSH
- `userconf.txt`: one line, `superbird:<hash>`. Make the hash with `openssl passwd -6` on any Linux box.
- `wpa_supplicant.conf`:

```
country=US
ctrl_interface=DIR=/var/run/wpa_supplicant GROUP=netdev
update_config=1

network={
    ssid="YOUR_SSID"
    psk="YOUR_WIFI_PASSWORD"
    key_mgmt=WPA-PSK
}
```

The Zero 2 W only does **2.4 GHz** Wi-Fi.

## 3. If Wi-Fi never connects

Wi-Fi can stay **rfkill soft-blocked** until the Wi-Fi country is set, even with `country=US` in the
config. Get in another way (see [troubleshooting](troubleshooting.md#getting-into-a-pi-with-no-wi-fi)),
then:

```bash
sudo raspi-config nonint do_wifi_country US
sudo rfkill unblock wifi
```

## 4. Fix apt (Bullseye is out of support)

`security.debian.org` now returns 404 for Bullseye packages, so `apt full-upgrade` and `prep_host.sh`
fail. Point the security repository at the archive, or turn it off:

```bash
curl -sI http://archive.debian.org/debian-security/dists/bullseye-security/InRelease | head -1
# 200 OK:
sudo sed -i 's|http://security.debian.org/debian-security|http://archive.debian.org/debian-security|' /etc/apt/sources.list
# anything else:
sudo sed -i '/security.debian.org/s/^/#/' /etc/apt/sources.list
```

## 5. Run the host setup

With the Car Thing **unplugged**:

```bash
sudo apt update && sudo apt full-upgrade -y
wget https://raw.githubusercontent.com/bishopdynamics/superbird-debian-kiosk/main/prep_host.sh
bash prep_host.sh
sudo reboot
```

Then plug in the Car Thing:

- **Without the HAT:** into the Pi's **inner micro USB port (USB)**, not PWR IN, using a micro USB to
  USB-C **data** cable.
- **With the Waveshare HAT:** into one of the **HAT's USB-A ports**, using a USB-A to USB-C data cable.
  Leave the Pi's own micro USB data port **empty**, because the HAT's pogo pins use the same wires.

Power the Pi from a proper 5V 2.5A supply in **PWR IN**. The Pi also powers the Car Thing.

## 6. Where things are

| What | Address |
|---|---|
| Kiosk config, screen viewer, button simulator | `http://<host-ip>/` |
| Host Maintenance Center | `http://<host-ip>:9090/` |
| Car Thing SSH | `ssh -p 2022 superbird@<host-ip>` |
| Host SSH | `ssh superbird@<host-ip>` |

Reserve the host's IP address on your router.

## 7. Wired Ethernet with the Waveshare HAT

- Mount the Zero on the HAT's included standoffs, so the pogo pins press against the Zero's underside.
- Check that `lsusb` shows a hub (`1a40:0101`) and a Realtek `0bda:8152`, and that `ip -br link`
  shows `eth0`.
- **Fix the port forwards.** The kiosk's host setup writes every forward (web UI on 80, Car Thing SSH
  on 2022, VNC, DevTools) with `-i wlan0`, so they only work over Wi-Fi. On Ethernet the web UI and
  port 2022 refuse connections while the Maintenance Center (`:9090`, on the Pi itself) still works.
  Running this repo's installer on the Pi fixes it (and removes the DevTools forward). To do it by
  hand, change the rules to accept anything that isn't the Car Thing's own USB link:

```bash
sudo cp /etc/iptables/rules.v4 /etc/iptables/rules.v4.bak
sudo sed -i 's/-i wlan0/! -i usb0/' /etc/iptables/rules.v4
sudo sh -c 'iptables-restore < /etc/iptables/rules.v4'
sudo iptables -t nat -S PREROUTING     # every rule should show "! -i usb0"
```

  `/etc/iptables/rules.v4` loads at boot, so this sticks. Running `prep_host.sh` again, or
  **Update to Latest** in the Host Maintenance Center, writes the `wlan0` rules back. If you used the
  installer, it notices and fixes them again on its own. If you did it by hand, repeat it after either.
- Once Ethernet works, move your IP reservation to the HAT's MAC address and turn off Wi-Fi and
  Bluetooth:

```bash
sudo rfkill block wifi
echo "dtoverlay=disable-wifi" | sudo tee -a /boot/config.txt
echo "dtoverlay=disable-bt"   | sudo tee -a /boot/config.txt
```

If Ethernet ever fails after that, remove those lines from `config.txt` on the SD card from another
computer to get Wi-Fi back.
