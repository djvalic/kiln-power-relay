# shellcheck shell=sh
# Power relay plugin: shared code of the root scripts and the boot scripts.
# Sourced from root's copy of the plugin (/data/ad5x/plugins-root/power-relay,
# root-owned), never from the plugin's own folder.
#
# A relay board (for example BTT Relay V1.2) keeps mains on while its input
# sees the "on" level and cuts it some seconds after the input leaves it. A
# reboot resets the X2600, which releases the pin; this plugin drives it back
# to the "on" level as early in the start as Kiln OS lets it (init.d-early,
# right after /data is mounted, on Kiln OS with plugin API 1.16; the late
# init.d script otherwise). On a power-off it drives the "off" level once
# /data is unmounted, so the relay cuts mains after its delay.
#
# Test overrides: RELAY_SYS (/sys), RELAY_HOME (root's copy), RELAY_RUN
# (/run), RELAY_PROC (/proc), RELAY_RECOVERY_PINS (the recovery OS's pin
# list, /data/ad5x/recovery-pins).

RELAY_SYS=${RELAY_SYS:-/sys}
RELAY_HOME=${RELAY_HOME:-/data/ad5x/plugins-root/power-relay}
RELAY_RUN=${RELAY_RUN:-/run}
RELAY_PROC=${RELAY_PROC:-/proc}
# Kiln OS's recovery OS holds the J19 pins named here (Kiln OS 1.17, issue
# #98): a reboot into it for an update resets the pin, and without this the
# relay cuts mains in the middle of the update. Our line ends "# power-relay".
RELAY_RECOVERY_PINS=${RELAY_RECOVERY_PINS:-${RELAY_HOME%/*/*}/recovery-pins}
RELAY_CONF=$RELAY_HOME/relay.conf
# Set by a power-off that should cut mains (see README): Kiln OS's own
# power-off (when it writes it) or this plugin's poweroff.sh.
RELAY_POWEROFF_MARKS="$RELAY_RUN/ad5x-poweroff $RELAY_RUN/power-relay.poweroff"

# The X2600 pins this plugin may drive: the ones on header J19 (the RISC-V
# core's JTAG, not fitted at the factory), free in Kiln OS. Any other pin
# is refused: on this board they are in use or not on a header.
RELAY_PINS="PB0 PB1 PB2 PB3"

# relay_parse FILE: reads "pin = PB0" and "on_level = high|low" from FILE
# (data only, every value checked); sets PIN and LEVEL. Returns 1 with a
# message on stdout for anything else.
relay_parse() {
	[ -f "$1" ] && [ ! -L "$1" ] || { echo "power-relay: no settings file"; return 1; }
	PIN=$(sed -nE 's/^pin *= *(P[A-D][0-9]{1,2}) *$/\1/p' "$1" | tail -n 1)
	LEVEL=$(sed -nE 's/^on_level *= *(high|low) *$/\1/p' "$1" | tail -n 1)
	[ -n "$PIN" ] || { echo "power-relay: pin must be one of: $RELAY_PINS"; return 1; }
	case " $RELAY_PINS " in
	*" $PIN "*) ;;
	*) echo "power-relay: pin $PIN refused, use one of: $RELAY_PINS (header J19)"; return 1 ;;
	esac
	[ -n "$LEVEL" ] || { echo "power-relay: on_level must be high or low"; return 1; }
	return 0
}

# relay_gpio PIN: the sysfs GPIO number of PIN: the base of the port's
# gpiochip (labelled GPB on 6.6, GPIOB on mainline) + the pin number;
# without such a chip, 32 per port from A (PB0 = 32, PB12 = 44).
relay_gpio() {
	_port=$(echo "$1" | cut -c2) _n=$(echo "$1" | cut -c3-)
	case "$_n" in ''|*[!0-9]*) return 1 ;; esac
	[ "$_n" -le 31 ] || return 1
	for _c in "$RELAY_SYS"/class/gpio/gpiochip*; do
		[ -f "$_c/label" ] || continue
		case "$(cat "$_c/label")" in
		"GP$_port"|"GPIO$_port") echo $(( $(cat "$_c/base") + _n )); return 0 ;;
		esac
	done
	case "$_port" in A) _i=0 ;; B) _i=1 ;; C) _i=2 ;; D) _i=3 ;; *) return 1 ;; esac
	echo $(( _i * 32 + _n ))
}

# relay_drive NUMBER high|low: exports the GPIO if needed and makes it an
# output at that level in one write (direction "high"/"low": no glitch).
relay_drive() {
	_g=$RELAY_SYS/class/gpio
	[ -d "$_g/gpio$1" ] || echo "$1" > "$_g/export" 2>/dev/null
	[ -d "$_g/gpio$1" ] || return 1
	echo "$2" > "$_g/gpio$1/direction"
}

relay_other() { [ "$1" = high ] && echo low || echo high; }

# relay_load: reads root's own relay.conf (written by install.sh/update.sh)
relay_load() { relay_parse "$RELAY_CONF" >/dev/null; }

# relay_on [WHEN]: drive the configured pin to its "on" level, one log line
relay_on() {
	relay_load || { echo "power-relay: no valid relay.conf, nothing done"; return 1; }
	_num=$(relay_gpio "$PIN") || { echo "power-relay: no GPIO for $PIN"; return 1; }
	if relay_drive "$_num" "$LEVEL"; then
		echo "power-relay: ${1:-start}: $PIN (gpio$_num) $LEVEL, relay kept on"
	else
		echo "power-relay: ${1:-start}: could not drive $PIN (gpio$_num)"
		return 1
	fi
}

relay_poweroff_asked() {
	for _m in $RELAY_POWEROFF_MARKS; do [ -e "$_m" ] && return 0; done
	return 1
}

# relay_stop: on a power-off (a marker in /run), start a small waiter that
# drives the "off" level once /data is unmounted (or read-only), so the
# relay cuts mains after its delay. On a reboot or an unknown stop, the pin
# stays at "on": the reset releases it and the start drives it again.
relay_stop() {
	if ! relay_poweroff_asked; then
		echo "power-relay: stop: reboot or unknown, pin left on"
		return 0
	fi
	relay_load || return 0
	_num=$(relay_gpio "$PIN") || return 0
	_off=$(relay_other "$LEVEL")
	# The waiter must hold nothing on /data open (that would keep it from
	# unmounting): its own copy in /run, cwd /, no output.
	_w=$RELAY_RUN/power-relay-off.sh
	cat > "$_w" <<EOF
#!/bin/sh
trap '' TERM HUP INT
i=0
while [ \$i -lt 600 ]; do
	if ! grep -q ' /data ' "$RELAY_PROC/mounts" ||
		grep ' /data ' "$RELAY_PROC/mounts" | grep -q ' ro[ ,]'; then
		echo $_off > "$RELAY_SYS/class/gpio/gpio$_num/direction"
		exit 0
	fi
	sleep 0.1 2>/dev/null || sleep 1
	i=\$((i + 1))
done
echo $_off > "$RELAY_SYS/class/gpio/gpio$_num/direction"
EOF
	chmod 700 "$_w"
	# redirect the whole group: a pipe held by it would keep the stop waiting
	(cd / && exec setsid /bin/sh "$_w") </dev/null >/dev/null 2>&1 &
	echo "power-relay: stop: power-off, $PIN goes $_off once /data is unmounted"
}

# relay_boot_scripts: copy the boot scripts from root's copy into place
# relay_recovery_pin PIN LEVEL: our line in the recovery OS's pin list set
# to "PIN LEVEL"; relay_recovery_unpin: our line taken out. Other plugins'
# lines stay.
# The file goes when nothing is left in it. Root's, 0644, written whole.
relay_recovery_pin() {
	_f=$RELAY_RECOVERY_PINS
	[ -d "${_f%/*}" ] || return 0
	_t=$_f.new.$$
	{ [ -f "$_f" ] && [ ! -L "$_f" ] && grep -v '# power-relay$' "$_f"
	  [ -n "$1" ] && echo "$1 $2 # power-relay"; } > "$_t"
	if grep -q '^[[:space:]]*[^#[:space:]]' "$_t"; then
		chmod 644 "$_t" && mv -f "$_t" "$_f"
	else
		rm -f "$_t" "$_f"
	fi
}

relay_recovery_unpin() { relay_recovery_pin "" ""; }

relay_boot_scripts() {
	_pr=${RELAY_HOME%/*}
	mkdir -p "$_pr/init.d" "$_pr/init.d-early"
	cp ./init.d/S50power-relay "$_pr/init.d/S50power-relay"
	cp ./init.d-early/S05power-relay "$_pr/init.d-early/S05power-relay"
	chmod 755 "$_pr/init.d/S50power-relay" "$_pr/init.d-early/S05power-relay"
}
