import json
import os
import tempfile

from conf_root.agents.BasicAgent import BasicAgent


class JsonAgent(BasicAgent):
    default_extension = '.json'

    def load(self, cls):
        super().load(cls)
        location = cls.__CONF_LOCATION__
        if not os.path.exists(location):
            return {}
        with open(location, encoding='utf-8') as file:
            data = json.load(file)
        return data if data is not None else {}

    def save(self, instance):
        super().save(instance)
        location = instance.__CONF_LOCATION__
        data = self.model_dump(instance)
        directory = os.path.dirname(os.path.abspath(location))
        fd, temporary = tempfile.mkstemp(dir=directory, prefix='.conf-root-', suffix='.tmp')
        os.close(fd)
        try:
            with open(temporary, "w", encoding="utf-8") as file:
                json.dump(data, file)
            os.replace(temporary, location)
        finally:
            if os.path.exists(temporary):
                os.remove(temporary)
