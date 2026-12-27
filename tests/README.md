# Tests

```bash
pip install yattag aiohttp psutil
sh tests/run_tests.sh
```

The script downloads superbird-debian-kiosk **v2.0.1** and checks the installer against its real files:

- **`test_kiosk.py`** patches the kiosk, then runs it with the device-only parts replaced by stand-ins:
  - the config page's tabs, tab order and saving
  - the screen viewer box, both themes and the Home Assistant switch
  - the buttons, against a fake Chromium DevTools (HTTP and websocket): site switching, URLs left in the
    old Home Assistant boxes, closing extra tabs, page back, nothing breaking when DevTools is down
  - the rack features: knob cycling, return to Button 1, the night schedule (including wake on button
    press and restarts at night)
- **`test_installer.py`** covers the installer itself:
  - fresh install, re-run, uninstall
  - upgrading over the 0.1 patch scripts and over 1.3.1
  - refusing a file it doesn't recognise (such as after a kiosk update), and `--force`
  - a compile failure leaving every file untouched
  - moving Car Thing settings over
  - host mode: port forwards, removing DevTools, `--keep-devtools`, cleaning `/repo`, uninstall

They run on Python 3.9 (what the Car Thing and the Pi run on Bullseye) and newer.
