#!/bin/sh
# Power off and let the relay cut mains (run as root over SSH):
#   /data/ad5x/plugins-root/power-relay/poweroff.sh
# A plain "poweroff" leaves the relay on (it can't be told from a reboot).
: > /run/power-relay.poweroff
sync
exec poweroff
