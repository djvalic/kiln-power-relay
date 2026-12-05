# Changelog

## 0.2.0

- Kiln OS updates no longer cut mains. A reboot into Kiln OS's recovery
  system (an update, Boot into recovery) resets the pin too, and no plugin
  script runs there, so the relay switched the printer off in the middle
  of the update (reported on Kiln OS issue #98). The plugin now writes its
  pin and level into `/data/ad5x/recovery-pins`, which the recovery system
  of Kiln OS v1.2.0-rc9 and newer sets right after it starts; switching
  the plugin off takes the line out again. An older Kiln OS ignores the
  file. The update to rc9 itself still runs in the older recovery system:
  keep the relay on another way for that one update.

## 0.1.0

- First version (Kiln OS issue #98). Drives an X2600 pin on header J19
  (PB0 by default) to the level that keeps a mains relay on, right after
  `/data` is mounted at every start (an early boot script, plugin API
  1.16) and again with the normal boot scripts. On a power-off through
  `poweroff.sh` (or Kiln OS marking its own power-off) it drives the other
  level once `/data` is unmounted, so the relay cuts mains after its delay;
  on a reboot the pin is left on. Kiln OS marks its own power-off (touch
  screen, Fluidd, Mainsail) since v1.2.0-rc8. Settings in `settings.cfg`, checked
  strictly; only PB0 to PB3 are accepted.
