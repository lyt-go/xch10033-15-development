"""批次封堵联回归测试：批量封堵、在途样本处置、凭据幂等与送检核对。"""
from __future__ import annotations

import os
import tempfile
import unittest

os.environ.setdefault("WORKBENCH_DB", tempfile.mktemp(suffix=".sqlite3"))

from app.services import sealing  # noqa: E402
from app.services.monitor_well import MonitorWellService  # noqa: E402
from app.store import store  # noqa: E402


class SealingFlowTest(unittest.TestCase):
    def setUp(self):
        # 每个用例换一份全新的库，避免用例间串数据。
        path = tempfile.mktemp(suffix=".sqlite3")
        os.environ["WORKBENCH_DB"] = path
        store.path = __import__("pathlib").Path(path)
        store.__init__()

    def _sample(self, well_ref):
        return sealing.issue_sample(well_ref=well_ref, item="总砷", sample_no="GW-2-R3")

    def test_batch_seal_and_empty_well(self):
        self._sample("MONI-002")
        batch, message = sealing.seal_wells(
            [2, "MONI-003"], request_key="REQ-1", batch_date="2026-12-06")
        self.assertIn("2 张封堵凭据", message)
        self.assertEqual(batch["井位"], ["MONI-002", "MONI-003"])
        by_well = {cred["井位编号"]: cred for cred in batch["凭据"]}
        self.assertEqual(by_well["MONI-002"]["处置结论"], "待实验室核对原凭据")
        self.assertTrue(by_well["MONI-002"]["在途样本"])
        self.assertEqual(by_well["MONI-003"]["处置结论"], "可以封堵")
        self.assertEqual(by_well["MONI-003"]["在途样本"], [])

    def test_replay_does_not_issue_second_credential(self):
        batch, _ = sealing.seal_wells([2, 3], request_key="REQ-1")
        replay, message = sealing.seal_wells([2, 3], request_key="REQ-1")
        self.assertTrue(replay["重提"])
        self.assertIn("不再重复签发", message)
        self.assertEqual(len(store.rows(sealing.CREDENTIAL_MODULE)), 2)
        self.assertEqual(
            [cred["凭据编号"] for cred in replay["凭据"]],
            [cred["凭据编号"] for cred in batch["凭据"]],
        )

    def test_sealed_well_rejects_new_round_but_keeps_retry(self):
        self._sample("MONI-002")
        sealing.seal_wells([2], request_key="REQ-1")
        entry, message = sealing.issue_sample(well_ref="MONI-002", item="总砷")
        self.assertIsNone(entry)
        self.assertIn("不能再发新的采样任务", message)
        # 外业超时后的重试回传：按样品编号命中原记录，不复制样本。
        retry, retry_message = sealing.issue_sample(
            well_ref="MONI-002", item="总砷", sample_no="GW-2-R3")
        self.assertIsNotNone(retry)
        self.assertEqual(retry_message, "GW-2-R3 已回传，沿用原采样记录")
        self.assertEqual(len(store.rows("groundwater_test")), 6)

    def test_lab_submit_checks_original_credential(self):
        self._sample("MONI-002")
        sealing.seal_wells([2, 3], request_key="REQ-1")
        sample = next(
            row for row in store.rows("groundwater_test") if row.get("样品编号") == "GW-2-R3"
        )
        submitted, message = sealing.submit_sample(sample["id"], laboratory="市环境监测站")
        self.assertIn("SEAL-C-", message)
        self.assertEqual(submitted["status"], "已检测")
        self.assertEqual(submitted["轮次"], "第3轮")
        self.assertEqual(submitted["关联监测井"], "MONI-002")

    def test_lab_return_keeps_original_identity(self):
        entry, _ = self._sample("MONI-004")
        sealing.seal_wells([4], request_key="REQ-4")
        cleaned, message = sealing.return_sample(entry["id"], remark="管体破损")
        self.assertIn("需要交回", message)
        self.assertEqual(cleaned["status"], "已采样")
        self.assertEqual(cleaned["轮次"], "第1轮")
        self.assertEqual(cleaned["关联监测井"], "MONI-004")
        credential = sealing.latest_credential_for_well("MONI-004")
        self.assertEqual(credential["实验室处置"], "需要交回")

    def test_single_well_seal_cannot_repeat(self):
        service = MonitorWellService()
        first, message = service.run_action(2, "封堵登记")
        self.assertIn("已封堵登记", message)
        second, message = service.run_action(2, "封堵登记")
        self.assertIsNone(second)
        self.assertIn("已有一项生效封堵", message)
        self.assertEqual(len(store.rows(sealing.CREDENTIAL_MODULE)), 0)

    def test_samples_attached_to_batch_request(self):
        batch, message = sealing.seal_wells(
            [2, 3],
            request_key="REQ-1",
            samples=[{
                "well_ref": "MONI-002", "item": "总砷",
                "sample_no": "GW-2-R3", "sampled_at": "2026-12-05",
            }],
        )
        by_well = {cred["井位编号"]: cred for cred in batch["凭据"]}
        self.assertEqual(
            by_well["MONI-002"]["在途样本"][0]["样品编号"], "GW-2-R3")
        self.assertEqual(by_well["MONI-003"]["在途样本"], [])


if __name__ == "__main__":
    unittest.main()
