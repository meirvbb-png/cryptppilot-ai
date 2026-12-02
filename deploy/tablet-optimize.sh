#!/data/data/com.termux/files/usr/bin/bash
# Galaxy Tab S6 Lite (SM-P610/P615, One UI 5, Android 13) - lean setup for trading + bots.
# Runs in Termux over the device's own Wireless debugging (no root). Everything here is
# reversible: disabled apps come back with   adb shell pm enable <package>
# Usage (after pairing, see BOTS_README / chat):  bash tablet-optimize.sh <connect-port>
set -u
PORT="${1:?usage: tablet-optimize.sh <wireless-debugging-port>}"
command -v adb >/dev/null || pkg install -y android-tools >/dev/null
adb connect "localhost:$PORT" >/dev/null
A() { adb -s "localhost:$PORT" shell "$@" 2>&1; }
A echo ok | grep -q ok || { echo "ADB not connected - check Wireless debugging and the port"; exit 1; }

# Samsung / Google extras that run in the background and are not needed for trading.
# Never disabled: launcher, settings, keyboard, Play services/Store, Chrome, Wi-Fi, system UI.
PKGS="
com.samsung.android.bixby.agent com.samsung.android.bixby.wakeup com.samsung.android.bixby.service
com.samsung.android.app.settings.bixby com.samsung.android.bixbyvision.framework
com.samsung.android.visionintelligence com.samsung.android.svoiceime
com.samsung.android.app.spage com.samsung.android.app.routines com.samsung.android.app.tips
com.samsung.android.app.reminder com.samsung.android.forest
com.samsung.android.game.gamehome com.samsung.android.game.gametools com.samsung.android.game.gos
com.samsung.android.kidsinstaller com.sec.android.app.kidshome
com.samsung.android.knox.analytics.uploader com.samsung.android.beaconmanager
com.samsung.android.mdx com.samsung.android.mdx.kit com.samsung.android.mdx.quickboard
com.samsung.android.ardrawing com.samsung.android.aremoji com.samsung.android.arzone
com.samsung.android.app.watchmanagerstub com.samsung.android.smartswitchassistant
com.samsung.android.da.daagent com.samsung.android.dbsc
com.facebook.appmanager com.facebook.services com.facebook.system com.facebook.katana
com.microsoft.office.excel com.microsoft.office.word com.microsoft.office.powerpoint
com.microsoft.skydrive com.microsoft.office.officehubrow com.linkedin.android com.netflix.mediaclient
com.google.android.apps.tachyon com.google.android.apps.youtube.music com.google.android.videos
com.google.android.apps.magazines com.google.android.apps.books
ru.mail.search.electroscope
"
echo "== Disabling background extras (reversible)"
for p in $PKGS; do
  out=$(A pm disable-user --user 0 "$p")
  case "$out" in *"new state: disabled"*) echo "  off: $p";; esac
done

echo "== Faster animations (0.5x)"
for k in window_animation_scale transition_animation_scale animator_duration_scale; do
  A settings put global "$k" 0.5 >/dev/null
done

echo "== Keep Termux (bots) running in the background"
A dumpsys deviceidle whitelist +com.termux >/dev/null
A cmd appops set com.termux RUN_IN_BACKGROUND allow >/dev/null
A cmd appops set com.termux RUN_ANY_IN_BACKGROUND allow >/dev/null
A am set-standby-bucket com.termux active >/dev/null
# Android 12+ "phantom process killer" would kill long-running Termux processes
A device_config set_sync_disabled_for_tests persistent >/dev/null
A device_config put activity_manager max_phantom_processes 2147483647 >/dev/null
A settings put global settings_enable_monitor_phantom_procs false >/dev/null

echo "== Stay awake while charging (Wi-Fi on, screen may sleep)"
A settings put global stay_on_while_plugged_in 0 >/dev/null
A settings put global wifi_sleep_policy 2 >/dev/null

echo "== Done. Free memory now:"
A cat /proc/meminfo | grep -E "MemAvailable"
