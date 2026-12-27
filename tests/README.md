# Tests

```bash
pip install yattag aiohttp psutil
sh tests/run_tests.sh
```

The script downloads superbird-debian-kiosk **v2.0.1** and checks the installer against its real files:

- **`test_kiosk.py`** patches the kiosk, then runs it with the device-only parts replaced by stand-ins:
  - the config page: an untouched page posts every setting back unchanged (including values from older
    versions), its tabs, the Car Thing drawing or portrait screen, escaping, the page frame, logs and the
    page script's pieces
  - the buttons, against a fake Chromium DevTools (HTTP and websocket): site switching, URLs left in the
    old Home Assistant boxes, closing extra tabs, page back, nothing breaking when DevTools is down
  - the knob wheel, including a slow screen (frames never pile up), and Button 5 as Home
  - the rack features: return to the home page, the night schedule (including wake on button press and
    restarts at night)
  - the button listener: only real presses are queued, no per-event pause, and a stopped listener lets go
    of the buttons right away
  - the status board: reading checks (and refusing anything odd), ping, port and web checks against real
    local servers, failures first, the alert banner (threshold, back dismisses it, it returns after a
    recovery, waking the screen at night), `status` as a site, display health, and the status page
- **`test_installer.py`** covers the installer itself:
  - fresh install, re-run, uninstall
  - upgrading over the 0.1 patch scripts and over 1.3.1
  - refusing a file it doesn't recognise (such as after a kiosk update), and `--force`
  - a compile failure leaving every file untouched
  - moving Car Thing settings over
  - host mode: port forwards, removing DevTools, `--keep-devtools`, cleaning `/repo`, uninstall
  - auto re-apply on both devices: after a kiosk update, refusing a newer kiosk, uninstall
  - low memory mode: merged Chromium flags, the zram script and service (including when the Car Thing's
    systemd won't reload)

They run on Python 3.9 (what the Car Thing and the Pi run on Bullseye) and newer.
