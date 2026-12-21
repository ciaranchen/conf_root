import argparse
import json
import os
import tempfile
import threading
import unittest
import urllib.parse
import urllib.request
from dataclasses import dataclass
from http.server import HTTPServer
from typing import Optional

from pydantic import BaseModel

from conf_root import ConfRoot
from conf_root.agents.BasicAgent import BasicAgent
from conf_root.agents.JsonAgent import JsonAgent
from conf_root.agents.YamlAgent import SingleFileYamlAgent
from conf_root.run_http import get_field_info, make_handler


class TestAgentContracts(unittest.TestCase):
    def test_distinct_same_named_classes_have_distinct_single_file_sections(self):
        with tempfile.TemporaryDirectory() as directory:
            location = os.path.join(directory, 'shared.yml')

            def make_config(default_value):
                @ConfRoot(agent_class=SingleFileYamlAgent).config(location)
                @dataclass
                class Settings:
                    value: int = default_value
                return Settings

            first = make_config(1)
            second = make_config(2)
            first()
            second()
            self.assertNotEqual(first.__CONF_AGENT__.class_name(first), second.__CONF_AGENT__.class_name(second))
            self.assertEqual(first().value, 1)
            self.assertEqual(second().value, 2)

    def test_json_agent_reads_missing_and_empty_files_as_empty_config(self):
        with tempfile.TemporaryDirectory() as directory:
            @ConfRoot(agent_class=JsonAgent).config(os.path.join(directory, 'settings.json'))
            @dataclass
            class Settings:
                value: int = 7

            self.assertEqual(Settings().value, 7)
            with open(Settings.__CONF_LOCATION__, 'w', encoding='utf-8') as file:
                file.write('null')
            self.assertEqual(Settings().value, 7)

    def test_serialization_omits_callables_in_mappings_and_lists(self):
        class Config(BaseModel):
            values: list
            mapping: dict

        instance = Config(values=[1, len, 2], mapping={'ok': 1, 'skip': len})
        dumped = BasicAgent.model_dump(instance)
        self.assertEqual(dumped, {'values': [1, 2], 'mapping': {'ok': 1}})


class TestHttpContracts(unittest.TestCase):
    def test_field_metadata_distinguishes_required_and_optional(self):
        class Model(BaseModel):
            required: int
            optional: Optional[int] = None

        required = get_field_info('required', Model.model_fields['required'])
        optional = get_field_info('optional', Model.model_fields['optional'])
        self.assertTrue(required['is_required'])
        self.assertFalse(optional['is_required'])
        self.assertTrue(optional['is_optional'])

    def test_real_post_validates_typed_list_and_optional_fields(self):
        @ConfRoot().config(os.path.join(tempfile.gettempdir(), 'http-contract.yml'))
        class Config(BaseModel):
            count: int = 1
            values: list[int] = []
            optional: Optional[int] = None

        handler = make_handler({Config: Config})
        server = HTTPServer(('127.0.0.1', 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)
        body = urllib.parse.urlencode({'count': '5', 'values': '[2, 3]', 'optional': ''}).encode()
        request = urllib.request.Request(
            f'http://127.0.0.1:{server.server_port}/Config', data=body, method='POST'
        )
        with urllib.request.urlopen(request) as response:
            html = response.read().decode()
        self.assertIn('Configuration saved', html)
        config = Config()
        self.assertEqual((config.count, config.values, config.optional), (5, [2, 3], None))


class TestArgparseContracts(unittest.TestCase):
    def test_false_zero_and_optional_single_value_are_preserved(self):
        parser = argparse.ArgumentParser()
        parser.add_argument('--count', type=int, default=0)
        parser.add_argument('--enabled', action='store_true')
        parser.add_argument('--maybe', nargs='?', const='present', default=None)
        model = ConfRoot().from_argparse(parser, filename=os.path.join(tempfile.gettempdir(), 'cli-contract.yml'))
        parsed = parser.parse_args([])
        config = model(**vars(parsed))
        self.assertEqual(config.count, 0)
        self.assertFalse(config.enabled)
        self.assertIsNone(config.maybe)
        self.assertEqual(parser.parse_args(['--maybe']).maybe, 'present')


if __name__ == '__main__':
    unittest.main()
