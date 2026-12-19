import os
import unittest
from dataclasses import dataclass
import argparse

from conf_root import ConfRoot


class TestPriority(unittest.TestCase):
    def setUp(self):
        self.filename = 'test_priority.yml'

    def tearDown(self):
        try:
            os.remove(self.filename)
        except FileNotFoundError:
            pass

    def test_priority_file(self):
        """测试优先级为'file'时，文件内容优先于参数"""
        @ConfRoot(priority='file').config(self.filename)
        @dataclass
        class AppConfig:
            name: str = 'default'
            value: int = 42

        # 第一次创建实例，生成配置文件
        app_config1 = AppConfig(name='created', value=100)
        self.assertEqual(app_config1.name, 'created')
        self.assertEqual(app_config1.value, 100)

        # 手动修改配置文件
        with open(self.filename, 'w') as f:
            f.write('name: modified\nvalue: 200\n')

        # 第二次创建实例，应该使用文件中的值
        app_config2 = AppConfig(name='override', value=300)
        self.assertEqual(app_config2.name, 'modified')  # 文件值优先
        self.assertEqual(app_config2.value, 200)  # 文件值优先

    def test_priority_param(self):
        """测试优先级为'param'时，参数优先于文件内容"""
        @ConfRoot(priority='param').config(self.filename)
        @dataclass
        class AppConfig:
            name: str = 'default'
            value: int = 42

        # 第一次创建实例，生成配置文件
        app_config1 = AppConfig(name='created', value=100)
        self.assertEqual(app_config1.name, 'created')
        self.assertEqual(app_config1.value, 100)

        # 手动修改配置文件
        with open(self.filename, 'w') as f:
            f.write('name: modified\nvalue: 200\n')

        # 第二次创建实例，应该使用参数值
        app_config2 = AppConfig(name='override', value=300)
        self.assertEqual(app_config2.name, 'override')  # 参数值优先
        self.assertEqual(app_config2.value, 300)  # 参数值优先

    def test_command_line_override_has_highest_priority(self):
        parser = argparse.ArgumentParser()
        parser.add_argument('--existing', default='kept')
        ConfRoot.add_cli_overrides(parser)
        args, unknown = parser.parse_known_args([
            '--existing', 'custom', '--cover', 'AppConfig.database_host', '123host', '--other'
        ])

        @ConfRoot(agent_class=None).config(cli_args=args)
        @dataclass
        class AppConfig:
            database_host: str = 'localhost'
            database_port: int = 5432

        app_config = AppConfig(database_host='file-host')

        self.assertEqual(app_config.database_host, '123host')
        self.assertEqual(app_config.database_port, 5432)
        self.assertEqual(args.existing, 'custom')
        self.assertEqual(unknown, ['--other'])

    def test_file_priority_recursively_merges_nested_values(self):
        @ConfRoot(priority='file').config(self.filename)
        @dataclass
        class AppConfig:
            database: dict = None

        with open(self.filename, 'w', encoding='utf-8') as config_file:
            config_file.write('database:\n  host: file-host\n')

        config = AppConfig(database={'port': 5432, 'host': 'param-host'})
        self.assertEqual(config.database, {'port': 5432, 'host': 'file-host'})

    def test_param_priority_recursively_merges_nested_values(self):
        @ConfRoot(priority='param').config(self.filename)
        @dataclass
        class AppConfig:
            database: dict = None

        with open(self.filename, 'w', encoding='utf-8') as config_file:
            config_file.write('database:\n  host: file-host\n  port: 3306\n')

        config = AppConfig(database={'host': 'param-host'})
        self.assertEqual(config.database, {'host': 'param-host', 'port': 3306})

    def test_cli_override_recursively_merges_nested_values(self):
        parser = argparse.ArgumentParser()
        ConfRoot.add_cli_overrides(parser)
        args, _ = parser.parse_known_args([
            '--cover', 'AppConfig.database.host', 'cli-host'
        ])

        @ConfRoot(agent_class=None).config(cli_args=args)
        @dataclass
        class AppConfig:
            database: dict = None

        config = AppConfig(database={'host': 'param-host', 'port': 5432})
        self.assertEqual(config.database, {'host': 'cli-host', 'port': 5432})

    def test_command_line_override_uses_field_type(self):
        parser = ConfRoot.add_cli_overrides(argparse.ArgumentParser())
        args = parser.parse_args(['--cover', 'AppConfig.value', '300'])

        @ConfRoot(agent_class=None).config(cli_args=args)
        @dataclass
        class AppConfig:
            value: int = 42

        app_config = AppConfig()

        self.assertEqual(app_config.value, 300)

    def test_conflicting_cli_override_paths_raise_clear_error(self):
        parser = ConfRoot.add_cli_overrides(argparse.ArgumentParser())
        args = parser.parse_args([
            '--cover', 'AppConfig.database', 'raw',
            '--cover', 'AppConfig.database.host', 'nested',
        ])

        @ConfRoot(agent_class=None).config(cli_args=args)
        @dataclass
        class AppConfig:
            database: dict = None

        with self.assertRaisesRegex(ValueError, 'Conflicting configuration override paths'):
            AppConfig()

    def test_cli_override_rejects_empty_path_segment(self):
        parser = ConfRoot.add_cli_overrides(argparse.ArgumentParser())
        args = parser.parse_args(['--cover', 'AppConfig.database..host', 'value'])

        @ConfRoot(agent_class=None).config(cli_args=args)
        @dataclass
        class AppConfig:
            database: dict = None

        with self.assertRaisesRegex(ValueError, 'Invalid configuration override path'):
            AppConfig()
