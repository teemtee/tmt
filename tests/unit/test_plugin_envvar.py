from types import SimpleNamespace

import pytest

from tmt.options import plugin_environment_variable_name
from tmt.steps import PluginEnvVar, parse_plugin_environment_variable_name
from tmt.utils.environment import Environment


@pytest.mark.parametrize(
    ('name', 'plugin_ids', 'expected'),
    [
        (
            'TMT_PLUGIN_PREPARE_VERIFY_INSTALLATION_VERIFY',
            ['shell', 'verify-installation'],
            ('prepare', 'verify-installation', 'verify'),
        ),
        (
            'TMT_PLUGIN_PREPARE_FOO_BAR_BAZ',
            ['foo', 'foo-bar'],
            ('prepare', 'foo-bar', 'baz'),
        ),
        (
            'TMT_PLUGIN_REPORT_POLARION_PROJECT_ID',
            ['polarion'],
            ('report', 'polarion', 'project-id'),
        ),
        (
            'TMT_PLUGIN_PREPARE_UNKNOWN_OPTION',
            ['shell'],
            ('prepare', 'unknown', 'option'),
        ),
    ],
)
def test_parse_plugin_environment_variable_name(
    name: str, plugin_ids: list[str], expected: tuple[str, str, str]
) -> None:
    assert parse_plugin_environment_variable_name(name, plugin_ids) == expected


@pytest.mark.parametrize('name', ['PATH', 'TMT_PLUGIN_PREPARE_SHELL'])
def test_parse_plugin_environment_variable_name_ignores_incomplete_names(name: str) -> None:
    assert parse_plugin_environment_variable_name(name, ['shell']) is None


def test_plugin_envvar_from_environment_uses_registered_plugin_ids() -> None:
    supported_methods = SimpleNamespace(
        iter_plugin_ids=lambda: iter(['shell', 'verify-installation'])
    )
    step = SimpleNamespace(
        name='prepare', _plugin_base_class=SimpleNamespace(_supported_methods=supported_methods)
    )
    environment = Environment({'TMT_PLUGIN_PREPARE_VERIFY_INSTALLATION_VERIFY': 'true'})

    envvar = next(PluginEnvVar.from_environment(environment, step))

    assert envvar.how == 'verify-installation'
    assert envvar.key == 'verify'


def test_dashed_plugin_generates_documented_envvar() -> None:
    assert (
        plugin_environment_variable_name('prepare', 'verify-installation', 'verify')
        == 'TMT_PLUGIN_PREPARE_VERIFY_INSTALLATION_VERIFY'
    )


def test_plugin_envvar_from_environment_without_method_registry() -> None:
    step = SimpleNamespace(name='prepare', _plugin_base_class=SimpleNamespace())
    environment = Environment({'TMT_PLUGIN_PREPARE_SHELL_SCRIPT': 'true'})

    envvar = next(PluginEnvVar.from_environment(environment, step))

    assert envvar.how == 'shell'
    assert envvar.key == 'script'
    assert envvar.plugin_class is None
