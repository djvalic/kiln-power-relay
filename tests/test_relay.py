#!/usr/bin/env python3
"""Offline tests of the power relay plugin's root scripts: the settings are
read strictly, the pin maps to the right sysfs GPIO on 6.6 and mainline,
the pin is driven in one write, a stop drives "off" only on a power-off,
and the scripts follow Kiln OS's rules for root scripts."""
import os
import re
import shutil
import stat
import subprocess
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
ROOT = os.path.join(REPO, "root")
RELAY = os.path.join(ROOT, "relay.sh")
BOOT = [os.path.join(ROOT, "init.d", "S50power-relay"),
        os.path.join(ROOT, "init.d-early", "S05power-relay")]
# The printer runs BusyBox sh: the whole file runs again with it (Rules)
SH = os.environ.get("RELAY_SH", "/bin/sh").split()
SCRIPTS = [os.path.join(ROOT, n) for n in
           ("install.sh", "update.sh", "uninstall.sh", "poweroff.sh")]


class Box:
    """A fake /sys, /run, /proc and root's copy in a temp folder."""

    def __init__(self, chips=(("GPB", 32),), gpios=(32,)):
        self.dir = tempfile.mkdtemp()
        self.sys = os.path.join(self.dir, "sys")
        self.run = os.path.join(self.dir, "run")
        self.proc = os.path.join(self.dir, "proc")
        self.home = os.path.join(self.dir, "plugins-root", "power-relay")
        self.plugin = os.path.join(self.dir, "plugin")
        g = os.path.join(self.sys, "class", "gpio")
        os.makedirs(g)
        open(os.path.join(g, "export"), "w").close()
        for i, (label, base) in enumerate(chips):
            c = os.path.join(g, "gpiochip%d" % base)
            os.makedirs(c)
            open(os.path.join(c, "label"), "w").write(label + "\n")
            open(os.path.join(c, "base"), "w").write("%d\n" % base)
        for n in gpios:
            os.makedirs(os.path.join(g, "gpio%d" % n))
            open(os.path.join(g, "gpio%d" % n, "direction"), "w").write("in\n")
        for d in (self.run, self.proc, self.plugin):
            os.makedirs(d)
        shutil.copytree(ROOT, self.home)
        self.mounts("/dev/mmcblk0p7 /data ext4 rw,noatime 0 0\n")

    def mounts(self, text):
        open(os.path.join(self.proc, "mounts"), "w").write(text)

    def env(self):
        e = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "RELAY_SYS": self.sys,
             "RELAY_RUN": self.run, "RELAY_PROC": self.proc,
             "RELAY_HOME": self.home, "PLUGIN": "power-relay",
             "PLUGIN_DIR": self.plugin, "KILN_ACTION": "install"}
        return e

    def sh(self, code):
        return subprocess.run(SH + ["-c", ". %s\n%s" % (RELAY, code)],
                              env=self.env(), capture_output=True, text=True,
                              cwd=self.home)

    def direction(self, n):
        return open(os.path.join(self.sys, "class", "gpio", "gpio%d" % n,
                                 "direction")).read().strip()

    def settings(self, text):
        open(os.path.join(self.plugin, "settings.cfg"), "w").write(text)

    def close(self):
        shutil.rmtree(self.dir)


class Settings(unittest.TestCase):
    def setUp(self):
        self.b = Box()

    def tearDown(self):
        self.b.close()

    def parse(self, text):
        self.b.settings(text)
        r = self.b.sh('relay_parse "$PLUGIN_DIR/settings.cfg" && echo "$PIN $LEVEL"')
        return r.returncode, r.stdout.strip()

    def test_shipped_settings(self):
        shutil.copy(os.path.join(REPO, "settings.cfg"), self.b.plugin)
        r = self.b.sh('relay_parse "$PLUGIN_DIR/settings.cfg" && echo "$PIN $LEVEL"')
        self.assertEqual(r.stdout.strip(), "PB0 high")

    def test_good(self):
        for pin in ("PB0", "PB1", "PB2", "PB3"):
            for level in ("high", "low"):
                self.assertEqual(self.parse("pin = %s\non_level = %s\n" % (pin, level)),
                                 (0, "%s %s" % (pin, level)))
        self.assertEqual(self.parse("pin=PB2\non_level=low\n"), (0, "PB2 low"))

    def test_refused(self):
        for text in ("pin = PB7\non_level = high\n",     # Wi-Fi power
                     "pin = PC11\non_level = high\n",    # heartbeat
                     "pin = PE9\non_level = high\n",     # no such port here
                     "pin = PB0; reboot\non_level = high\n",
                     "pin = $(reboot)\non_level = high\n",
                     "pin = pb0\non_level = high\n",
                     "pin = PB0\non_level = on\n",
                     "pin = PB0\n",
                     "on_level = high\n",
                     ""):
            code, out = self.parse(text)
            self.assertNotEqual(code, 0, text)
            self.assertIn("power-relay:", out, text)

    def test_link_refused(self):
        os.symlink("/etc/passwd", os.path.join(self.b.plugin, "settings.cfg"))
        r = self.b.sh('relay_parse "$PLUGIN_DIR/settings.cfg"')
        self.assertNotEqual(r.returncode, 0)


class Mapping(unittest.TestCase):
    def gpio(self, chips, pin):
        b = Box(chips=chips, gpios=())
        try:
            return b.sh("relay_gpio %s" % pin).stdout.strip()
        finally:
            b.close()

    def test_66_labels(self):
        chips = (("GPA", 0), ("GPB", 32), ("GPC", 64), ("GPD", 96))
        self.assertEqual(self.gpio(chips, "PB0"), "32")
        self.assertEqual(self.gpio(chips, "PB12"), "44")   # docs/pinout-ad5x.md
        self.assertEqual(self.gpio(chips, "PC11"), "75")

    def test_mainline_labels_any_base(self):
        chips = (("GPIOA", 512), ("GPIOB", 544), ("GPIOC", 576))
        self.assertEqual(self.gpio(chips, "PB0"), "544")
        self.assertEqual(self.gpio(chips, "PB3"), "547")

    def test_no_chip_formula(self):
        self.assertEqual(self.gpio((), "PB0"), "32")
        self.assertEqual(self.gpio((), "PD5"), "101")

    def test_bad_pin(self):
        self.assertEqual(self.gpio((), "PB32"), "")


class Drive(unittest.TestCase):
    def test_install_drives_on_and_places_boot_scripts(self):
        b = Box()
        try:
            b.settings("pin = PB0\non_level = high\n")
            r = subprocess.run(SH + ["./install.sh"], env=b.env(),
                               capture_output=True, text=True, cwd=b.home)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(b.direction(32), "high")
            self.assertIn("PB0 (gpio32) high", r.stdout)
            self.assertEqual(open(os.path.join(b.home, "relay.conf")).read(),
                             "pin = PB0\non_level = high\n")
            pr = os.path.dirname(b.home)
            for p in ("init.d/S50power-relay", "init.d-early/S05power-relay"):
                self.assertTrue(os.access(os.path.join(pr, p), os.X_OK), p)
        finally:
            b.close()

    def test_recovery_pin_line(self):
        """install writes our line for Kiln OS's recovery OS, update moves
        it with the settings, other plugins' lines stay, uninstall takes
        ours away and the file goes when it is empty."""
        b = Box()
        pins = os.path.join(b.dir, "recovery-pins")
        try:
            def run(script):
                r = subprocess.run(SH + ["./" + script], env=b.env(),
                                   capture_output=True, text=True, cwd=b.home)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            b.settings("pin = PB0\non_level = high\n")
            run("install.sh")
            self.assertEqual(open(pins).read(), "PB0 high # power-relay\n")
            self.assertEqual(stat.S_IMODE(os.stat(pins).st_mode), 0o644)
            open(pins, "a").write("PB2 low # other\n")
            b.settings("pin = PB1\non_level = low\n")
            os.makedirs(os.path.join(b.sys, "class", "gpio", "gpio33"))
            run("update.sh")
            self.assertEqual(open(pins).read(),
                             "PB2 low # other\nPB1 low # power-relay\n")
            run("uninstall.sh")
            self.assertEqual(open(pins).read(), "PB2 low # other\n")
            os.remove(pins)
            run("install.sh")
            run("uninstall.sh")
            self.assertFalse(os.path.exists(pins))
        finally:
            b.close()

    def test_recovery_pin_link_replaced(self):
        """a link in the file's place is replaced, never written through"""
        b = Box()
        pins = os.path.join(b.dir, "recovery-pins")
        target = os.path.join(b.dir, "elsewhere")
        try:
            open(target, "w").write("keep\n")
            os.symlink(target, pins)
            b.settings("pin = PB0\non_level = high\n")
            r = subprocess.run(SH + ["./install.sh"], env=b.env(),
                               capture_output=True, text=True, cwd=b.home)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertFalse(os.path.islink(pins))
            self.assertEqual(open(target).read(), "keep\n")
            self.assertEqual(open(pins).read(), "PB0 high # power-relay\n")
        finally:
            b.close()

    def test_install_refuses_bad_settings(self):
        b = Box()
        try:
            b.settings("pin = PC11\non_level = high\n")
            r = subprocess.run(SH + ["./install.sh"], env=b.env(),
                               capture_output=True, text=True, cwd=b.home)
            self.assertNotEqual(r.returncode, 0)
            self.assertEqual(b.direction(32), "in")
            self.assertFalse(os.path.exists(os.path.join(b.home, "relay.conf")))
        finally:
            b.close()

    def test_active_low(self):
        b = Box()
        try:
            open(os.path.join(b.home, "relay.conf"), "w").write("pin = PB0\non_level = low\n")
            r = b.sh("relay_on early")
            self.assertEqual(r.returncode, 0, r.stdout)
            self.assertEqual(b.direction(32), "low")
        finally:
            b.close()

    def test_no_conf_does_nothing(self):
        b = Box()
        try:
            r = b.sh("relay_on early")
            self.assertNotEqual(r.returncode, 0)
            self.assertEqual(b.direction(32), "in")
        finally:
            b.close()


class Stop(unittest.TestCase):
    def setUp(self):
        self.b = Box()
        open(os.path.join(self.b.home, "relay.conf"), "w").write("pin = PB0\non_level = high\n")
        self.b.sh("relay_on")

    def tearDown(self):
        self.b.close()

    def test_reboot_leaves_on(self):
        r = self.b.sh("relay_stop")
        self.assertIn("pin left on", r.stdout)
        self.assertEqual(self.b.direction(32), "high")
        self.assertFalse(os.path.exists(os.path.join(self.b.run, "power-relay-off.sh")))

    def wait_dir(self, want):
        for _ in range(50):
            if self.b.direction(32) == want:
                return True
            time.sleep(0.1)
        return False

    def test_poweroff_waits_for_data(self):
        open(os.path.join(self.b.run, "power-relay.poweroff"), "w").close()
        r = self.b.sh("relay_stop")
        self.assertIn("goes low once /data is unmounted", r.stdout)
        time.sleep(0.5)
        self.assertEqual(self.b.direction(32), "high")   # /data still mounted
        self.b.mounts("/dev/root / squashfs ro 0 0\n")
        self.assertTrue(self.wait_dir("low"))

    def test_poweroff_data_read_only(self):
        open(os.path.join(self.b.run, "ad5x-poweroff"), "w").close()
        self.b.sh("relay_stop")
        self.b.mounts("/dev/mmcblk0p7 /data ext4 ro,noatime 0 0\n")
        self.assertTrue(self.wait_dir("low"))

    def test_waiter_holds_nothing_on_data(self):
        open(os.path.join(self.b.run, "power-relay.poweroff"), "w").close()
        self.b.sh("relay_stop")
        w = open(os.path.join(self.b.run, "power-relay-off.sh")).read()
        self.assertNotIn("/data/ad5x", w)
        self.b.mounts("")


class Rules(unittest.TestCase):
    """Kiln OS's rules for root scripts (docs/plugin-root-hooks.md)."""

    def test_shellcheck(self):
        if not shutil.which("shellcheck"):
            self.skipTest("no shellcheck")
        r = subprocess.run(["shellcheck", "-x", "-P", "SCRIPTDIR", "-s", "sh", RELAY]
                           + SCRIPTS + BOOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_executable_and_named(self):
        for p in SCRIPTS + BOOT:
            self.assertTrue(os.stat(p).st_mode & stat.S_IXUSR, p)
            self.assertTrue(open(p).readline().startswith("#!/bin/sh"), p)
        for p in BOOT:
            self.assertRegex(os.path.basename(p), r"^S[0-9]{2}power-relay$")

    def test_plugin_dir_only_read_as_data(self):
        # never run or source anything from PLUGIN_DIR (user klipper can write it)
        for p in [RELAY] + SCRIPTS + BOOT:
            for line in open(p):
                if "PLUGIN_DIR" in line and not line.lstrip().startswith("#"):
                    self.assertIn('relay_parse "$PLUGIN_DIR/settings.cfg"', line, p)
        for p in BOOT:
            self.assertIn(". /data/ad5x/plugins-root/power-relay/relay.sh", open(p).read())

    def test_busybox_sh(self):
        if os.environ.get("RELAY_SH") or not shutil.which("busybox"):
            self.skipTest("already BusyBox, or no busybox here")
        r = subprocess.run(["python3", __file__], capture_output=True, text=True,
                           env=dict(os.environ, RELAY_SH="busybox sh"), timeout=300)
        self.assertEqual(r.returncode, 0, r.stderr[-3000:])

    def test_only_plain_files(self):
        for d, _, files in os.walk(ROOT):
            for f in files:
                p = os.path.join(d, f)
                self.assertTrue(os.path.isfile(p) and not os.path.islink(p), p)
                self.assertFalse(re.search(r"\.pyc$", f), p)


if __name__ == "__main__":
    unittest.main()
