import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from http.server import HTTPServer

from conf_root import ConfRoot
from conf_root.run_http import extract_classes_from_file, make_handler, run_http


class TestAutoSaveToggle(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.location = os.path.join(self.tmpdir.name, 'cfg.yml')

    def test_auto_save_false_does_not_write_on_init(self):
        @ConfRoot(auto_save=False).config(self.location)
        @dataclass
        class AppConfig:
            name: str = 'default'
            value: int = 42

        cfg = AppConfig(name='manual')
        self.assertEqual(cfg.name, 'manual')
        self.assertFalse(os.path.exists(AppConfig.__CONF_LOCATION__))

        cfg.save_configuration()
        self.assertTrue(os.path.exists(AppConfig.__CONF_LOCATION__))
        with open(AppConfig.__CONF_LOCATION__, encoding='utf-8') as f:
            self.assertIn('name: manual', f.read())

    def test_default_still_auto_saves(self):
        @ConfRoot().config(self.location)
        @dataclass
        class AppConfig:
            name: str = 'default'

        AppConfig()
        self.assertTrue(os.path.exists(AppConfig.__CONF_LOCATION__))

    def test_absolute_path_is_preserved(self):
        @ConfRoot().config(self.location)
        @dataclass
        class AppConfig:
            name: str = 'default'

        AppConfig(name='absolute')
        self.assertEqual(AppConfig.__CONF_LOCATION__, self.location)
        self.assertTrue(os.path.exists(self.location))

    def test_context_can_disable_auto_save(self):
        @ConfRoot().config(self.location)
        @dataclass
        class AppConfig:
            name: str = 'default'

        AppConfig.model_validate({}, context={'conf_root_auto_save': False})
        self.assertFalse(os.path.exists(AppConfig.__CONF_LOCATION__))


class TestTrustedExtraction(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.marker = os.path.join(self.tmpdir.name, 'executed.marker')
        self.source = os.path.join(self.tmpdir.name, 'cfgdefs.py')
        with open(self.source, 'w', encoding='utf-8') as f:
            f.write(f"open({self.marker!r}, 'w').close()\n")
            f.write("from dataclasses import dataclass\n")
            f.write("from conf_root import ConfRoot\n\n")
            f.write("@ConfRoot(agent_class=None).config\n")
            f.write("@dataclass\n")
            f.write("class Cfg:\n    name: str = 'x'\n")

    def test_untrusted_file_is_not_executed(self):
        with self.assertRaises(PermissionError):
            extract_classes_from_file(self.source)
        self.assertFalse(os.path.exists(self.marker))

    def test_trusted_file_is_executed(self):
        classes = extract_classes_from_file(self.source, trusted=True)
        self.assertEqual([c.__name__ for c in classes], ['Cfg'])
        self.assertTrue(os.path.exists(self.marker))


class TestWebPostSaveCount(unittest.TestCase):
    def setUp(self):
        try:
            import jinja2  # noqa: F401
        except ImportError:
            self.skipTest('jinja2 not installed')
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.location = os.path.join(self.tmpdir.name, 'web.yml')

        tmp = self

        @ConfRoot().config(tmp.location)
        @dataclass
        class AppConfig:
            name: str = 'default'
            value: int = 42

        self.cfg_cls = AppConfig
        self.save_count = 0
        agent = AppConfig.__CONF_AGENT__
        original_save = agent.save

        def counting_save(instance):
            tmp.save_count += 1
            return original_save(instance)

        agent.save = counting_save

        handler = make_handler({AppConfig: AppConfig})
        self.server = HTTPServer(('127.0.0.1', 0), handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.shutdown)

    def _post(self, data):
        body = urllib.parse.urlencode(data).encode('utf-8')
        req = urllib.request.Request(
            f'http://127.0.0.1:{self.port}/AppConfig',
            data=body,
            method='POST',
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, resp.read().decode('utf-8')

    def test_valid_post_saves_exactly_once(self):
        self.save_count = 0
        status, _ = self._post({'name': 'webbed', 'value': '123'})
        self.assertEqual(status, 200)
        self.assertEqual(self.save_count, 1)
        with open(self.cfg_cls.__CONF_LOCATION__, encoding='utf-8') as f:
            content = f.read()
        self.assertIn('name: webbed', content)
        self.assertIn('value: 123', content)

    def test_invalid_post_returns_form_without_saving(self):
        self._post({'name': 'ok', 'value': '1'})
        self.save_count = 0
        # 把之前保存的文件删掉，避免文件合并逻辑用旧数据覆盖坏值
        os.remove(self.cfg_cls.__CONF_LOCATION__)
        status, body = self._post({'name': 'bad', 'value': 'not_an_int'})
        self.assertEqual(status, 200)
        self.assertEqual(self.save_count, 0)
        self.assertIn('value', body)


class TestRemoteBindGuard(unittest.TestCase):
    def test_run_http_refuses_non_loopback_by_default(self):
        with self.assertRaises(ValueError):
            run_http({}, host='0.0.0.0', port=0)


if __name__ == '__main__':
    unittest.main()
