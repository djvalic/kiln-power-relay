#!/bin/sh
# Power relay switched off: the boot scripts go (Kiln OS removes init.d's
# too; init.d-early's on an OS without the early phase). The pin is left as
# it is: driving it "off" now would cut mains in a few seconds. Without the
# plugin, the next reboot or power-off behaves as without a relay hook.
# shellcheck source=relay.sh
. ./relay.sh
_pr=${RELAY_HOME%/*}
rm -f "$_pr/init.d/S50power-relay" "$_pr/init.d-early/S05power-relay"
relay_recovery_unpin
echo "power-relay: off; the pin is left as it is until the next start"
