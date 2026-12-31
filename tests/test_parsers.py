"""Parser tests against real captured ssdiag output (English upstream build)."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from nv_gui.parsers import parse_dump, parse_inventory  # noqa: E402

FIX = os.path.join(HERE, "fixtures")


def read(name: str) -> str:
    with open(os.path.join(FIX, name), encoding="utf-8-sig", errors="replace") as fh:
        return fh.read()


class InventoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inv = parse_inventory(read("inventory_sample.txt"))

    def test_version_and_system(self):
        self.assertEqual(self.inv.version, "0.9.14")
        self.assertIn("Windows 11", self.inv.os)
        self.assertIn("i9-13980HX", self.inv.cpu)
        self.assertIn("Polestar H770", self.inv.board)
        self.assertTrue(self.inv.bios.startswith("5.27"))

    def test_gpu(self):
        self.assertEqual(len(self.inv.gpus), 1)
        g = self.inv.gpus[0]
        self.assertEqual(g.index, 1)
        self.assertIn("RTX 4070 SUPER", g.name)
        self.assertEqual(g.vendor_id, "10de")
        self.assertEqual(g.device_id, "2783")
        self.assertEqual(g.subsys, "469619DA")
        self.assertEqual(g.bdf, "01:00.0")
        self.assertEqual(g.family, "ad10x")
        self.assertEqual(g.arch, "Ada")
        self.assertIs(g.in_scope, True)
        self.assertEqual(g.vbios, "95.04.69.00.cf")
        self.assertEqual(g.driver, "621.47")
        self.assertEqual(g.driver_full, "32.0.16.2147")
        self.assertEqual(g.rtd3, "absent")
        self.assertEqual(g.select_id, "10de:2783")

    def test_platform(self):
        p = self.inv.platform
        self.assertEqual(p.secure_boot, "OFF")
        self.assertEqual(p.hvci, "OFF")
        self.assertEqual(p.hvci_runtime, "clear")
        self.assertEqual(p.blocklist, "OFF")
        self.assertIs(p.advisory_clean, True)
        self.assertEqual(p.advisories, [])


class DumpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dump = parse_dump(read("dump_sample.txt"))

    def test_inventory_prefix_reused(self):
        self.assertEqual(self.dump.inventory.version, "0.9.14")
        self.assertEqual(self.dump.inventory.gpus[0].device_id, "2783")

    def test_matrix(self):
        mx = self.dump.matrix
        self.assertIsNotNone(mx)
        self.assertEqual(mx.die, "AD104")
        self.assertEqual((mx.gpc_count, mx.tpc_per_gpc, mx.sm_per_tpc), (5, 6, 2))
        self.assertEqual(mx.rows[0][0], "OFF")
        self.assertEqual(mx.rows[1][0], "REC")
        self.assertEqual(mx.total_tpc, 30)
        self.assertEqual(mx.active_tpc, 28)
        self.assertEqual(mx.rec_tpc, 1)
        self.assertEqual(mx.off_tpc, 1)
        self.assertEqual(mx.def_tpc, 0)
        self.assertEqual((mx.active_sm, mx.total_sm, mx.reclaimable_sm), (56, 60, 2))

    def test_state(self):
        d = self.dump
        self.assertEqual(d.ss0, "02005030")
        self.assertEqual(d.ss1, "00000006")
        self.assertFalse(d.ss_unlocked)
        self.assertEqual(d.feat_plm, "ffffff8f")
        self.assertFalse(d.feat_gate_open)
        self.assertEqual(d.reconfig_plm, "ffffff8f")
        self.assertFalse(d.reconfig_gate_open)
        self.assertEqual(d.readout1, "00410080")
        self.assertEqual(d.verdict_family, "ada")
        self.assertEqual(d.verdict, "NOT_UNLOCKED")
        self.assertFalse(d.verdict_unlocked)
        self.assertEqual(d.canary_a, "0x00000000")
        self.assertTrue(d.canary_cleared)


class LocalizedBuildTests(unittest.TestCase):
    """Token-based parsing must survive a Chinese-localized build of ssdiag."""

    def test_zh_dump(self):
        text = read("dump_sample.txt")
        text = (text.replace("TPC die:", "TPC 芯片：")
                    .replace("cuts:", "切口：")
                    .replace("total:", "合计：")
                    .replace("closed (stock)", "关闭（出厂）")
                    .replace("GPU 1 family:", "GPU 1 家族：")
                    .replace("PLATFORM: Secure Boot", "平台：安全启动")
                    .replace("ADVISORY: none of the known pre-flight cautions apply",
                             "注意：无已知的前置注意事项适用"))
        d = parse_dump(text)
        self.assertEqual(d.matrix.die, "AD104")
        self.assertEqual((d.matrix.active_sm, d.matrix.total_sm), (56, 60))
        self.assertEqual(d.matrix.rows[1][0], "REC")
        self.assertEqual(d.verdict, "NOT_UNLOCKED")
        self.assertEqual(d.ss0, "02005030")
        self.assertEqual(d.inventory.gpus[0].family, "ad10x")
        self.assertIs(d.inventory.gpus[0].in_scope, True)
        self.assertEqual(d.inventory.platform.secure_boot, "OFF")
        self.assertIs(d.inventory.platform.advisory_clean, True)


class RobustnessTests(unittest.TestCase):
    def test_garbage_in(self):
        inv = parse_inventory("hello world\nno gpu here\n")
        self.assertEqual(inv.gpus, [])
        self.assertIsNone(inv.platform.secure_boot)
        d = parse_dump("")
        self.assertIsNone(d.matrix)
        self.assertFalse(d.ss_unlocked)


class RegressionTests(unittest.TestCase):
    """Defects found in review: zero-padded SS1, split SS pair, GSP parentheses, matrix geometry."""

    def test_ss_unlocked_accepts_zero_padded_values(self):
        d = parse_dump("SS0=0x88888888 SS1=0x00000008\nVERDICT [ada]: UNLOCKED\n")
        self.assertTrue(d.ss_unlocked)
        self.assertTrue(d.unlocked)

    def test_verdict_only_unlock(self):
        d = parse_dump("SS0=0x02005030 SS1=0x00000006\nVERDICT [ada]: UNLOCKED\n")
        self.assertFalse(d.ss_unlocked)
        self.assertTrue(d.unlocked)

    def test_ss_pair_on_separate_lines(self):
        d = parse_dump("SS0=0x88888888\nnoise in between\nSS1=0x00000008\n")
        self.assertEqual((d.ss0, d.ss1), ("88888888", "00000008"))

    def test_gsp_parenthesised_value(self):
        inv = parse_inventory("GPU 1 driver: 32.0.16.2147 (621.47); EnableGpuFirmware unset (LEGACY mode)\n")
        self.assertEqual(inv.gpus[0].gsp, "unset (LEGACY mode)")

    def test_matrix_keeps_extra_rows_and_pads_short_rows(self):
        text = ("TPC die: AD104 (PMC_BOOT_0=0x00000000 die=0x0; 2 GPC x 3 TPC x 2 SM)\n"
                "GPC0 [ON ] [ON ] [ON ]\n"
                "GPC1 [ON ] [REC]\n"
                "GPC2 [OFF] [ON ] [DEF]\n")
        mx = parse_dump(text).matrix
        self.assertEqual((mx.gpc_count, mx.tpc_per_gpc), (3, 3))
        self.assertEqual(mx.rows[1], ["ON", "REC", "??"])
        self.assertEqual(mx.total_tpc, 9)
        self.assertEqual((mx.active_tpc, mx.rec_tpc, mx.off_tpc, mx.def_tpc), (5, 1, 1, 1))

    def test_gates_are_numeric(self):
        d = parse_dump("0x00823804 = 0xFFFFFFFF\n0x008200d8 = 0xFFFFFFFF\n")
        self.assertTrue(d.feat_gate_open)
        self.assertTrue(d.reconfig_gate_open)


if __name__ == "__main__":
    unittest.main()
