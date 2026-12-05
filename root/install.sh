#!/bin/sh
# Power relay switched on (ENABLE_PLUGIN NAME=power-relay ROOT=1) or updated:
# reads settings.cfg from the plugin's folder as data (every value checked),
# keeps the result in root's own relay.conf, puts the boot scripts in place
# and drives the pin to its "on" level now.
# shellcheck source=relay.sh
. ./relay.sh
relay_parse "$PLUGIN_DIR/settings.cfg" || exit 1
printf 'pin = %s\non_level = %s\n' "$PIN" "$LEVEL" > ./relay.conf.new
mv ./relay.conf.new ./relay.conf
relay_boot_scripts
# The recovery OS holds the pin too (Kiln OS 1.17; an older one ignores it)
relay_recovery_pin "$PIN" "$LEVEL"
relay_on "$KILN_ACTION"
