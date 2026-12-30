"""모델·서버 없이 도는 시험: 릴리스 고정 파일 해시, 설정 예시의 칸, 운영 코드 불러오기, 대화 턴 한도.
실행: python -m unittest discover -s tests"""

import importlib
import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault('CURRICULUM_OPS_SETTINGS', str(ROOT / 'config/settings.example.json'))
sys.path.insert(0, str(ROOT / 'src/curriculum_ops'))

import common  # noqa: E402


class ReleaseTest(unittest.TestCase):
    def test_release_pins_match(self):
        root, profile = common.verify_release(common.read_release())
        self.assertEqual(root, (ROOT / 'release').resolve())
        self.assertEqual(profile['model'], common.SETTINGS['model']['name'])
        self.assertEqual(profile['course_count'], 325)

    def test_tampered_file_is_refused(self):
        release = common.read_release()
        pins = json.loads(Path(release['pins']).read_bytes())
        name = sorted(pins)[0]
        broken = dict(release, pins_sha256='0' * 64)
        with self.assertRaises(AssertionError):
            common.verify_release(broken)
        self.assertIn(name, pins)


class SettingsTest(unittest.TestCase):
    def test_example_has_every_section(self):
        example = json.loads((ROOT / 'config/settings.example.json').read_bytes())
        for key in ('version', 'release', 'model', 'remote', 'gpus', 'service', 'neo4j', 'state_dir', 'local_tools'):
            self.assertIn(key, example)
        self.assertFalse(example['service']['records'])
        self.assertEqual(example['service']['conversation_limit_turns'], 30)
        self.assertEqual(example['service']['turn_seconds'], 30)
        self.assertEqual(example['service']['writing_grace_seconds'], 60)


class ImportTest(unittest.TestCase):
    def test_modules_import_without_side_effects(self):
        for name in ('local_procs', 'public_display', 'delivery_recovery', 'neo4j_operating'):
            importlib.import_module(name)


if __name__ == '__main__':
    unittest.main()
