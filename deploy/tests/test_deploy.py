"""Verify successful release records survive failed deployment attempts."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class DeployTests(unittest.TestCase):
    def test_failures_preserve_last_successful_image_and_configuration(self):
        with tempfile.TemporaryDirectory(prefix='chatdev-deploy-') as directory:
            root = Path(directory)
            shutil.copy(Path(__file__).resolve().parents[1] / 'deploy.sh', root)
            binary = root / 'bin'
            binary.mkdir()
            docker = binary / 'docker'
            docker.write_text('''#!/usr/bin/env bash
set -eu
if [[ "$1" == load && "${FAIL_STAGE:-}" == load ]]; then exit 41; fi
if [[ "$1" == compose && "$*" == *" up "* && "${FAIL_STAGE:-}" == startup ]]; then exit 42; fi
if [[ "$1" == compose && "$*" == *" port app 8080" ]]; then
  if [[ "${FAIL_STAGE:-}" == binding ]]; then echo 127.0.0.1:8080; else echo 0.0.0.0:8080; fi
fi
if [[ "$1" == compose && "$*" == *" exec "* && "${FAIL_STAGE:-}" == health ]]; then exit 43; fi
''')
            docker.chmod(0o755)
            env = dict(os.environ, PATH=str(binary) + ':' + os.environ['PATH'])

            def deploy(version, fail=''):
                (root / 'VERSION').write_text(version + '\n')
                (root / '.env').write_text('API_KEY=test-' + version + '\n')
                (root / 'compose.yaml').write_text('# compose-' + version + '\n')
                return subprocess.run(
                    [os.environ.get('CHATDEV_TEST_BASH', 'bash'), 'deploy.sh'],
                    cwd=root, env=dict(env, FAIL_STAGE=fail), capture_output=True, text=True,
                )

            # A legacy version file alone is not a verified success snapshot.
            (root / 'version.env').write_text('CHATDEV_VERSION=legacy-attempt\n')
            result = deploy('A')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse((root / 'previous-version.env').exists())
            for stage in ('load', 'startup', 'binding', 'health'):
                with self.subTest(stage=stage):
                    result = deploy('B-' + stage, stage)
                    self.assertNotEqual(result.returncode, 0)
                    for name in ('version.env', 'successful-version.env'):
                        self.assertEqual((root / name).read_text(), 'CHATDEV_VERSION=A\n')
                    self.assertEqual((root / 'successful-app.env').read_text(), 'API_KEY=test-A\n')
                    self.assertEqual((root / 'successful-compose.yaml').read_text(), '# compose-A\n')
                    self.assertFalse((root / 'previous-version.env').exists())

            result = deploy('C')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((root / 'version.env').read_text(), 'CHATDEV_VERSION=C\n')
            self.assertEqual((root / 'successful-app.env').read_text(), 'API_KEY=test-C\n')
            self.assertEqual((root / 'previous-version.env').read_text(), 'CHATDEV_VERSION=A\n')
            self.assertEqual((root / 'previous-app.env').read_text(), 'API_KEY=test-A\n')
            self.assertEqual((root / 'previous-compose.yaml').read_text(), '# compose-A\n')
            for name in ('successful-app.env', 'previous-app.env'):
                self.assertEqual((root / name).stat().st_mode & 0o777, 0o600)


if __name__ == '__main__':
    unittest.main()
