#!/bin/sh
# Run the installer and kiosk tests against the real upstream kiosk source.
# Needs: git, python3 3.9+, and pip packages yattag aiohttp psutil.
set -e
cd "$(dirname "$0")/.."
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
git clone -q --depth 1 --branch v2.0.1 https://github.com/bishopdynamics/superbird-debian-kiosk.git "$T/upstream"
UP="$T/upstream/files/data/scripts"
# older versions of this project, for the upgrade tests (skipped if the tags aren't there)
OLD=""; OLDP=""
if git show v1.3.1:installer/crm_install.py > "$T/crm_install_1.3.1.py" 2>/dev/null; then OLD="$T/crm_install_1.3.1.py"; fi
mkdir -p "$T/patches-0.1"
if git rev-parse -q --verify v0.1.0 > /dev/null; then
  OLDP="$T/patches-0.1"
  for f in 01_buttons_browser.py 02_back_button_tabs.py 03_unassign_knob.sh 04_site_buttons.py 05_site_buttons_navigate.py 06_landscape_viewer.sh; do
    git show "v0.1.0:patches/$f" > "$OLDP/$f"
  done
fi
cp -r "$UP" "$T/scripts"
python3 -I -c "import importlib.util,sys; s=importlib.util.spec_from_file_location('crm','installer/rackthing_install.py'); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); sys.exit(m.install_files(sys.argv[1], False, False, False))" "$T/scripts" > /dev/null
python3 -I tests/test_kiosk.py "$T/scripts"
python3 -I tests/test_installer.py "$UP" installer/rackthing_install.py "$OLD" "$OLDP"
echo "All tests passed."
