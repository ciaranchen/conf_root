import logging
import os.path
import os
import tempfile
from ruamel.yaml import YAML

from conf_root.agents.BasicAgent import BasicAgent

logger = logging.getLogger(__name__)


class YamlAgent(BasicAgent):
    default_extension = '.yml'

    @staticmethod
    def get_yaml():
        yaml = YAML()
        yaml.preserve_quotes = True
        yaml.indent(mapping=2, sequence=4, offset=2)
        return yaml

    def load(self, cls):
        super().load(cls)
        location = cls.__CONF_LOCATION__
        if not os.path.exists(location):
            return {}
        with open(location, encoding='utf-8') as file:
            # 将dict展开为对象。
            data = self.get_yaml().load(file)
        return data if data is not None else {}

    def save(self, instance):
        super().save(instance)
        location = instance.__CONF_LOCATION__
        # 将dict转换为YAML并写入文件
        data = self.model_dump(instance)
        directory = os.path.dirname(os.path.abspath(location))
        fd, temporary = tempfile.mkstemp(dir=directory, prefix='.conf-root-', suffix='.tmp')
        os.close(fd)
        try:
            with open(temporary, "w", encoding="utf-8") as file:
                self.get_yaml().dump(data, file)
            os.replace(temporary, location)
        finally:
            if os.path.exists(temporary):
                os.remove(temporary)


class SingleFileYamlAgent(YamlAgent):
    """
    Similar with yaml agent, but save in single file.
    """
    default_extension: str = '.yml'

    def exist(self, cls) -> bool:
        return self.class_name(cls) in self._load(cls)

    def _load(self, cls):
        location = cls.__CONF_LOCATION__
        if not os.path.exists(location):
            return {}
        with open(location, 'r', encoding='utf-8') as f:
            data = self.get_yaml().load(f)
        return data if data is not None else {}

    def load(self, cls):
        BasicAgent.load(self, cls)
        res = self._load(cls)
        name = self.class_name(cls)
        return res.get(name, {})

    def save(self, instance) -> None:
        BasicAgent.save(self, instance)
        total_data = self._load(instance)
        name = self.class_name(instance.__class__)
        total_data[name] = self.model_dump(instance)

        location = instance.__CONF_LOCATION__
        directory = os.path.dirname(os.path.abspath(location))
        fd, temporary = tempfile.mkstemp(dir=directory, prefix='.conf-root-', suffix='.tmp')
        os.close(fd)
        try:
            with open(temporary, 'w', encoding='utf-8') as f:
                self.get_yaml().dump(total_data, f)
            os.replace(temporary, location)
        finally:
            if os.path.exists(temporary):
                os.remove(temporary)
