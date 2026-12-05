# Changelog

## 0.1.0 (unreleased)

- First version (Kiln OS issue #98). Drives an X2600 pin on header J19
  (PB0 by default) to the level that keeps a mains relay on, right after
  `/data` is mounted at every start (an early boot script, plugin API
  1.16) and again with the normal boot scripts. On a power-off through
  `poweroff.sh` (or Kiln OS marking its own power-off) it drives the other
  level once `/data` is unmounted, so the relay cuts mains after its delay;
  on a reboot the pin is left on. Kiln OS marks its own power-off (touch
  screen, Fluidd, Mainsail) since v1.2.0-rc8. Settings in `settings.cfg`, checked
  strictly; only PB0 to PB3 are accepted.
