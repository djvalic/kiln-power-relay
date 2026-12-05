# Power relay

A Kiln OS plugin for the Flashforge AD5X that keeps a mains power relay
(for example a BTT Relay V1.2) on through a reboot, and lets it cut mains
after a power-off.

Such a relay watches one input: while the input is at its "on" level it
keeps mains on; some seconds after the input leaves that level (10 to
20 s, depending on the relay's firmware) it opens. A reboot resets the
printer's processor, which releases the pin, and without this plugin
Kiln OS drives it again only about 45 seconds into the start: the relay
has cut power by then (issue #98).

This plugin drives the pin back to "on" right after the printer's data
partition is mounted, a few seconds after Kiln's kernel starts (an early
boot script, Kiln OS plugin API 1.16), and again with the normal boot
scripts.

> **Mains voltage.** The relay switches mains. Wire and test it with the
> printer unplugged, and follow the relay's own instructions. This plugin
> only drives a 3.3 V logic pin.

## What it does

| When | The pin |
|---|---|
| Plugin switched on | Driven to the "on" level at once |
| Every start | Driven to "on" right after `/data` is mounted (Kiln's boot loader: about 4 s after the kernel starts; Flashforge's boot loader: after the chainload to Kiln's kernel, later) and again with the normal boot scripts |
| Reboot | Left at "on". The reset releases it; the start drives it again |
| Power-off from the touch screen, Fluidd or Mainsail, or through `poweroff.sh` | Driven to the other level once `/data` is unmounted: the relay cuts mains after its delay |
| Any other power-off (a plain `poweroff` over SSH) | Left at "on": the printer is off but the relay keeps mains on. Use `poweroff.sh` |
| Plugin switched off | Left as it is (driving it "off" would cut mains). The next start doesn't drive it |

## Wiring

Header **J19** on the main board (not fitted at the factory) carries four
free X2600 pins. It is the RISC-V core's JTAG header; Kiln OS doesn't use
it.

| J19 pin | X2600 pin | Setting |
|---|---|---|
| TMS | PB0 | `pin = PB0` (default) |
| TDI | PB1 | `pin = PB1` |
| TDO | PB2 | `pin = PB2` |
| TCK | PB3 | `pin = PB3` |
| GND | | the relay's GND |

The pins are 3.3 V. Other X2600 pins are refused: on the AD5X they are in
use or not on a header.

## Setup

1. Wire the relay's input to a J19 pin and GND.
2. Set the pin and the level in `settings.cfg` (Fluidd: the `plugins`
   folder, `power-relay`):

   ```
   pin = PB0
   on_level = high
   ```

   `on_level` is the level that keeps mains on: `high` for a BTT Relay
   V1.2, `low` for a relay board that switches on a low input.
3. Switch the plugin on: HelixScreen Settings > Plugins, or
   `INSTALL_PLUGIN NAME=power-relay ENABLE=1 ROOT=1`. It asks for root,
   because driving a GPIO needs it.

After changing `settings.cfg`: `DISABLE_PLUGIN NAME=power-relay`, then
`ENABLE_PLUGIN NAME=power-relay ROOT=1`.

`KILN_POWER_RELAY` in the console shows where the settings and the log
are. Each start and stop writes one line to
`/data/ad5x/kiln-log/plugins-root.log` (`power-relay: early: PB0 (gpio32)
high, relay kept on`).

## Powering off

A power-off can't be told from a reboot from inside the shutdown, so the
plugin cuts mains only when the power-off was marked:

- Kiln OS's own power-off (the touch screen, Fluidd, Mainsail): Kiln OS
  marks it (`/run/ad5x-poweroff`, plugin API 1.16);
- over SSH as root: `/data/ad5x/plugins-root/power-relay/poweroff.sh`
  (a plain `poweroff` isn't marked).

## If the relay still cuts power on a reboot

The early boot script runs a few seconds after Kiln's kernel starts. With
Flashforge's boot loader the printer first starts Flashforge's kernel and
then Kiln's, so the pin comes back later. If your relay's delay is too
short for that:

- install Kiln's own boot loader, or
- give the relay a longer delay. For the BTT Relay V1.2 there is open
  firmware with a configurable delay:
  [galagithub/btt_relay_os](https://github.com/galagithub/btt_relay_os)
  (flashing it is done on the relay board itself; follow its README).

## Kiln OS updates

A Kiln OS update restarts the printer into its recovery system, which
resets the pin as well. The plugin writes its pin and level into
`/data/ad5x/recovery-pins`, and the recovery system (Kiln OS v1.2.0-rc9
and newer) sets it again within seconds of the restart, before the relay's
delay runs out. The recovery system is updated by the main system after
its first full start on a new version, so the update **to** v1.2.0-rc9
still runs in the older recovery system, which doesn't hold the pin: for
that one update, keep the relay on another way (bridge its input, or plug
the printer in directly). Updates after it are covered.

After **Return to Flashforge firmware** nothing holds the pin: Flashforge's
firmware doesn't know about the relay. Disconnect the relay's input (or
bridge it on) before you go back to stock.

## Requirements

Kiln OS v1.2.0-rc8 or newer (plugin API 1.16, `requires_os`). Kiln's 6.6
or 7.3 kernel.

## Tested

On an AD5X with Kiln OS v1.2.0-rc8, Kiln's boot loader and the 6.6
kernel, with no relay connected (the pin's level read back from
`/sys/class/gpio`):

- switched on: PB0 driven high at once;
- reboot: the early boot script drove PB0 high again about 4 s after the
  kernel started (`S06ad5x-early-hooks` in `/run/ad5x-boot.log`), and the
  stop left it high;
- with `/data/ad5x/plugins-root/.off`: neither boot script ran, the pin
  was not driven; without it, both ran again.

Not tested yet on a printer: a real relay, the power-off path (the pin
dropping after `/data` is unmounted), the 7.3 kernel and Flashforge's boot
loader. Reports welcome in Kiln OS issue #98.

## Licence

GPL-3.0, as Kiln OS.
