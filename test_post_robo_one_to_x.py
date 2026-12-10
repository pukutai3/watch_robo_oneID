from contextlib import chdir
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import post_robo_one_to_x as x
from watch_robo_one import RobotPage


class XPostingTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(chdir(self.enterContext(tempfile.TemporaryDirectory())))
        self.enterContext(
            patch.dict(x.os.environ, {"GITHUB_ACTIONS": "true", "GITHUB_REF_NAME": "main"})
        )
        self.latest = self.enterContext(patch.object(x, "fetch_latest_robot_id", return_value=2022))
        self.scan = self.enterContext(patch.object(x, "scan_for_new_pages"))
        self.send = Mock(return_value="123456")
        self.sender = self.enterContext(patch.object(x, "make_sender", return_value=self.send))
        self.saved = []
        self.save = self.enterContext(patch.object(x, "checkpoint", side_effect=self.save_state))
        self.robot = RobotPage(2023, True, name="テストロボ", team_name="チーム")

    def save_state(self, state, branch):
        self.assertEqual(branch, "main")
        self.saved.append(state.copy())
        Path("x_state.json").write_text(json.dumps(state), encoding="utf-8")

    def test_first_run_records_current_id_without_posting_or_backfill(self):
        x.run(publish=True)
        self.assertEqual(self.saved, [{"last_seen_id": 2022}])
        self.scan.assert_not_called()
        self.send.assert_not_called()

    def test_preview_contains_required_fields_and_does_not_send_or_save(self):
        self.latest.return_value = 2023
        self.scan.return_value = [self.robot]
        with patch("builtins.print") as output:
            x.run(publish=False, since_id=2022)
        text = output.call_args_list[0].args[0]
        self.assertIn("テストロボ", text)
        self.assertIn("チーム", text)
        self.assertIn("https://www.robo-one.com/rankings/view/2023", text)
        self.sender.assert_not_called()
        self.save.assert_not_called()

    def test_success_persists_reservation_before_send_and_skips_on_next_run(self):
        x.run(publish=True)
        self.latest.return_value = 2023
        self.scan.side_effect = [[self.robot], []]

        def send(text, timeout):
            self.assertEqual(json.loads(x.STATE_FILE.read_text())["pending_id"], 2023)
            return "123456"

        self.send.side_effect = send
        x.run(publish=True)
        x.run(publish=True)
        self.assertEqual(self.scan.call_args_list[-1].args[:2], (2023, 2023))
        self.assertEqual(self.saved[-1], {"last_seen_id": 2023, "last_post_id": "123456"})
        self.send.assert_called_once()

    def test_uncertain_delivery_blocks_automatic_retry(self):
        x.run(publish=True)
        self.latest.return_value = 2023
        self.scan.return_value = [self.robot]
        self.send.side_effect = RuntimeError("uncertain delivery")
        with self.assertRaisesRegex(RuntimeError, "uncertain delivery"):
            x.run(publish=True)
        with self.assertRaisesRegex(RuntimeError, "needs reconciliation"):
            x.run(publish=True)
        self.send.assert_called_once()

    def test_failed_reservation_does_not_send(self):
        x.run(publish=True)
        self.latest.return_value = 2023
        self.scan.return_value = [self.robot]
        self.save.side_effect = RuntimeError("push rejected")
        with self.assertRaisesRegex(RuntimeError, "push rejected"):
            x.run(publish=True)
        self.send.assert_not_called()
