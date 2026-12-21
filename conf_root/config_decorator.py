from dataclasses import is_dataclass, MISSING, dataclass, fields as dataclass_fields
from typing import Optional, Type
import logging
from itertools import count

from pydantic import create_model, model_validator, Field as PydanticField, BaseModel as PydanticBaseModel

from conf_root.agents.BasicAgent import BasicAgent


logger = logging.getLogger(__name__)
_local_class_ids = count(1)


def _merge_config(base, override):
    """递归合并映射；非映射值（包括列表）由 override 整体替换。"""
    if not isinstance(base, dict) or not isinstance(override, dict):
        return override

    merged = base.copy()
    for key, value in override.items():
        if key in merged and isinstance(merged[key], dict) and isinstance(value, dict):
            merged[key] = _merge_config(merged[key], value)
        else:
            merged[key] = value
    return merged


def dataclass_to_pydantic(cls: Type, conf_root_instance) -> Type[PydanticBaseModel]:
    """将 dataclass 转换为 Pydantic 模型"""
    if isinstance(cls, type) and issubclass(cls, PydanticBaseModel):
        return cls
    
    if not is_dataclass(cls):
        cls = dataclass(cls)
    
    fields_dict = {}
    for field in dataclass_fields(cls):
        if field.default is not MISSING:
            fields_dict[field.name] = (field.type, field.default)
        elif field.default_factory is not MISSING:
            fields_dict[field.name] = (field.type, PydanticField(default_factory=field.default_factory))
        else:
            fields_dict[field.name] = (field.type, ...)
    
    return create_model(cls.__name__, **fields_dict)


def create_configuration_class(
    dynamic_model: Type[PydanticBaseModel],
    filename: str,
    conf_root_instance,
    cli_overrides=None,
) -> Type[PydanticBaseModel]:
    """创建配置类"""
    class ConfigurationClass(dynamic_model):
        __CONF_ROOT__ = conf_root_instance
        __CONF_CLASS_NAME__ = getattr(dynamic_model, '__CONF_CLASS_NAME__', dynamic_model.__name__)
        __CONF_AGENT__ = None
        __CONF_LOCATION__ = filename
        __CONF_AUTO_SAVE__ = conf_root_instance.auto_save

        @model_validator(mode='wrap')
        @classmethod
        def check_and_load(cls, param_data, handler, info):
            param_data = dict(param_data)
            overrides = cli_overrides
            if callable(overrides):
                overrides = overrides()
            if cls.__CONF_AGENT__ and cls.__CONF_AGENT__.exist(cls):
                file_data = cls.__CONF_AGENT__.load(cls)
                if conf_root_instance.priority == 'file':
                    param_data = _merge_config(param_data, file_data)
                else:
                    param_data = _merge_config(file_data, param_data)
            param_data = _merge_config(param_data, overrides)
            obj = handler(param_data)
            auto_save = cls.__CONF_AUTO_SAVE__
            if info.context and 'conf_root_auto_save' in info.context:
                auto_save = info.context['conf_root_auto_save']
            if obj.__CONF_AGENT__ and auto_save:
                obj.__CONF_AGENT__.save(obj)
            return obj

    return ConfigurationClass


def setup_configuration_methods(config_class: Type[PydanticBaseModel], conf_root_instance, filename: str):
    """设置配置类的方法"""
    from functools import update_wrapper
    
    if conf_root_instance.agent_class is not None:
        setattr(config_class, '__CONF_AGENT__', conf_root_instance.agent_class())
        setattr(config_class, '__CONF_LOCATION__', conf_root_instance.agent_class.formalize_filename(filename))

        def save_configuration(_self):
            agent = _self.__CONF_AGENT__
            return agent.save(_self)

        if not hasattr(config_class, 'save_configuration'):
            config_class.save_configuration = save_configuration


def create_config_decorator(conf_root_instance):
    """创建配置装饰器"""
    def extract_cli_overrides(cli_args, config_name):
        if cli_args is None:
            return {}
        values = vars(cli_args) if not isinstance(cli_args, dict) else cli_args
        overrides = {}
        for path, value in values.get('conf_root_overrides', []):
            target_class, separator, field_path = path.partition('.')
            if separator and target_class == config_name:
                target = overrides
                parts = field_path.split('.')
                if not field_path or any(not part for part in parts):
                    raise ValueError(f'Invalid configuration override path: {path!r}')
                for part in parts[:-1]:
                    if part in target and not isinstance(target[part], dict):
                        raise ValueError(f'Conflicting configuration override paths at {part!r}')
                    target = target.setdefault(part, {})
                if isinstance(target.get(parts[-1]), dict):
                    raise ValueError(f'Conflicting configuration override paths at {parts[-1]!r}')
                target[parts[-1]] = value
        return overrides

    def decorator(*args, **kwargs):
        cli_args = kwargs.get('cli_args')
        wrapper_kwargs = {key: value for key, value in kwargs.items() if key != 'cli_args'}

        def wrapper(cls, filename: Optional[str] = None):
            from functools import update_wrapper

            dynamic_model = dataclass_to_pydantic(cls, conf_root_instance)
            class_name = BasicAgent.class_name(cls)
            if '<locals>.' in cls.__qualname__:
                class_name = f'{class_name}.__conf_{next(_local_class_ids)}'
            dynamic_model.__CONF_CLASS_NAME__ = class_name

            if filename is None:
                filename = cls.__qualname__.replace('<locals>.', '')
            
            config_class = create_configuration_class(
                dynamic_model, filename, conf_root_instance,
                lambda: extract_cli_overrides(cli_args, cls.__name__),
            )
            update_wrapper(config_class, cls, updated=[])

            setup_configuration_methods(config_class, conf_root_instance, filename)

            return config_class

        if len(args) == 1 and isinstance(args[0], type):
            # 无参数情况下，相当于直接用类的定义调用decorator.
            # @config
            return wrapper(args[0], **wrapper_kwargs)
        if len(args) >= 1:
            # 有args的情况下，取第一个args为 config 名称。
            # @config('config'）
            return lambda cls: wrapper(cls, *args, **wrapper_kwargs)
        return lambda cls: wrapper(cls, **wrapper_kwargs)

    # 无args, 只有kwargs的情况下，直接给出decorator
    # @config() or @config(name='config')
    return decorator
