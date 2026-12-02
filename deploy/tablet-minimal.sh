#!/data/data/com.termux/files/usr/bin/bash
# "Trading + bots only" profile for Galaxy Tab S6 Lite (One UI 5 / Android 13), no root.
# Removes preinstalled apps for the main user (pm uninstall --user 0). Nothing touches the
# system partition, so a factory reset - or `cmd package install-existing <pkg>` - brings any
# of them back. Kept on purpose: launcher, System UI, Settings, keyboard, Wi-Fi, Play Store +
# Play services, Chrome + WebView, file picker, package installer, permission controller,
# Termux, TradingView, JustMarkets (if installed).
# Usage:  bash tablet-minimal.sh <adb-serial e.g. 10.0.0.9:45605>
set -u
SER="${1:?usage: tablet-minimal.sh <ip:port>}"
command -v adb >/dev/null || pkg install -y android-tools >/dev/null
adb connect "$SER" >/dev/null
A() { adb -s "$SER" shell "$@" 2>&1; }
A echo ok | grep -q ok || { echo "ADB not connected"; exit 1; }

REMOVE="
com.samsung.android.bixby.agent com.samsung.android.bixby.wakeup com.samsung.android.bixby.service
com.samsung.android.app.settings.bixby com.samsung.android.bixbyvision.framework
com.samsung.android.visionintelligence com.samsung.android.svoiceime com.samsung.android.intellivoiceservice
com.samsung.android.app.spage com.samsung.android.app.routines com.samsung.android.app.tips
com.samsung.android.app.reminder com.samsung.android.forest com.samsung.android.app.notes
com.samsung.android.calendar com.samsung.android.app.contacts com.samsung.android.contacts
com.samsung.android.messaging com.sec.android.app.camera com.sec.android.gallery3d
com.sec.android.app.voicenote com.sec.android.app.popupcalculator com.sec.android.app.clockpackage
com.samsung.android.email.provider com.samsung.android.app.memo com.samsung.android.app.dressroom
com.samsung.android.video com.samsung.android.app.music com.sec.android.app.myfiles
com.samsung.android.game.gamehome com.samsung.android.game.gametools com.samsung.android.game.gos
com.samsung.android.kidsinstaller com.sec.android.app.kidshome com.samsung.android.kids.launcher
com.samsung.android.knox.analytics.uploader com.samsung.android.beaconmanager
com.samsung.android.mdx com.samsung.android.mdx.kit com.samsung.android.mdx.quickboard
com.samsung.android.ardrawing com.samsung.android.aremoji com.samsung.android.arzone
com.samsung.android.app.watchmanagerstub com.samsung.android.smartswitchassistant com.sec.android.easyMover
com.samsung.android.da.daagent com.samsung.android.oneconnect com.samsung.android.galaxycontinuity
com.samsung.android.voc com.samsung.sree com.sec.penup com.sec.android.app.sbrowser
com.samsung.android.rubin.app com.samsung.android.app.cocktailbarservice com.samsung.android.app.sharelive
com.samsung.android.scloud com.samsung.android.mobileservice com.samsung.android.app.galaxyfinder
com.samsung.android.smartsuggestions com.samsung.android.app.updatecenter com.sec.android.app.samsungapps
com.samsung.android.themestore com.samsung.android.stickercenter com.samsung.android.wellbeing
com.samsung.android.dynamiclock com.samsung.android.app.appsedge com.samsung.android.app.taskedge
com.samsung.android.service.peoplestripe com.samsung.android.app.clipboardedge
com.google.android.youtube com.google.android.apps.youtube.music com.google.android.gm
com.google.android.apps.maps com.google.android.apps.docs com.google.android.apps.photos
com.google.android.apps.tachyon com.google.android.videos com.google.android.apps.magazines
com.google.android.apps.books com.google.android.googlequicksearchbox com.google.android.apps.subscriptions.red
com.google.android.apps.googleassistant com.google.android.keep com.google.android.calendar
com.google.android.apps.messaging com.google.android.contacts com.google.android.apps.wellbeing
com.google.android.feedback com.google.android.printservice.recommendation com.google.ar.core
com.facebook.appmanager com.facebook.services com.facebook.system com.facebook.katana
com.microsoft.office.excel com.microsoft.office.word com.microsoft.office.powerpoint com.microsoft.office.outlook
com.microsoft.skydrive com.microsoft.office.officehubrow com.microsoft.appmanager com.linkedin.android
com.netflix.mediaclient com.netflix.partner.activation com.spotify.music
com.vkontakte.android ru.ok.android ru.rostel com.yandex.browser ru.yandex.disk ru.yandex.searchplugin
ru.yandex.yandexmaps ru.mail.search.electroscope ru.yandex.market ru.mail.mailapp ru.vk.store
"
echo "== Removing preinstalled apps for this user (factory reset brings them back)"
n=0
for p in $REMOVE; do
  r=$(A pm uninstall -k --user 0 "$p")
  case "$r" in Success*) echo "  removed: $p"; n=$((n+1));; esac
done
echo "  total removed: $n"

echo "== Faster animations (0.5x)"
for k in window_animation_scale transition_animation_scale animator_duration_scale; do A settings put global "$k" 0.5 >/dev/null; done

echo "== Keep Termux (bots) alive in the background"
A dumpsys deviceidle whitelist +com.termux >/dev/null
A cmd appops set com.termux RUN_IN_BACKGROUND allow >/dev/null
A cmd appops set com.termux RUN_ANY_IN_BACKGROUND allow >/dev/null
A am set-standby-bucket com.termux active >/dev/null
A device_config set_sync_disabled_for_tests persistent >/dev/null
A device_config put activity_manager max_phantom_processes 2147483647 >/dev/null
A settings put global settings_enable_monitor_phantom_procs false >/dev/null
A settings put global wifi_sleep_policy 2 >/dev/null

echo "== Left on the tablet (user apps):"
A pm list packages -3 | sed 's/package://' | sort | tr '\n' ' '; echo
echo "== Free memory:"; A cat /proc/meminfo | grep MemAvailable
