from contextlib import nullcontext
from unittest.mock import MagicMock

import pytest

from tmt.base.core import DependencySimple
from tmt.steps.prepare import PreparePlugin
from tmt.steps.prepare.distgit import PrepareDistGit
from tmt.steps.prepare.install import PrepareInstall
from tmt.utils import Command, CommandOutput, PrepareError


def test_debuginfo(root_logger):
    """
    Check debuginfo package parsing
    """

    plugin = MagicMock(spec=PrepareInstall)

    PrepareInstall._prepare_installables(
        plugin,
        dependencies=[
            # Regular packages
            DependencySimple("wget"),
            DependencySimple("debuginfo-something"),
            DependencySimple("elfutils-debuginfod"),
            # Debuginfo packages
            DependencySimple("grep-debuginfo"),
            DependencySimple("elfutils-debuginfod-debuginfo"),
        ],
        directories=[],
        logger=root_logger,
    )

    assert plugin.packages == [
        "wget",
        "debuginfo-something",
        "elfutils-debuginfod",
    ]
    assert plugin.debuginfo_packages == [
        "grep",
        "elfutils-debuginfod",
    ]


@pytest.mark.parametrize(
    ('passes', 'expected_installs', 'expectation'),
    [
        # No `%generate_buildrequires`, a plain source rpm is created
        ([None], 1, nullcontext()),
        # Each pass of the generator reports more requirements
        (['tree', 'tree\njq', 'tree\njq\nbc', 'bc\njq\ntree'], 3, nullcontext()),
        # Requirements which never settle end up as an error
        (
            [f'tree = {i}' for i in range(10)],
            10,
            pytest.raises(PrepareError, match='still changing'),
        ),
    ],
    ids=['static', 'generated', 'unstable'],
)
def test_distgit_build_requires(
    passes, expected_installs, expectation, tmppath, root_logger, monkeypatch
):
    """
    Check build requires are installed until they stop changing
    """

    (tmppath / 'demo.spec').touch()
    remaining = iter(passes)
    installed = []
    requires = None

    def execute(command, **kwargs):
        nonlocal requires
        line = str(command)

        if 'rpmbuild -br' in line:
            requires = next(remaining)
            suffix = 'src.rpm' if requires is None else 'buildreqs.nosrc.rpm'
            return CommandOutput(f'Wrote: /tmp/SRPMS/demo-1-1.{suffix}', '')

        if 'builddep -y' in line:
            installed.append(requires)

        return CommandOutput(requires if 'rpm -qp' in line else '', '')

    guest = MagicMock()
    guest.facts.distro = 'Fedora Linux'
    guest.facts.package_manager = 'dnf'
    guest.package_manager.engine.prepare_command.return_value = (Command('dnf'), Command())
    guest.execute.side_effect = execute

    monkeypatch.setattr(PreparePlugin, 'go', MagicMock())
    monkeypatch.setattr(PrepareDistGit, 'is_dry_run', False)
    options = {'install_builddeps': True, 'require': []}
    monkeypatch.setattr(PrepareDistGit, 'get', lambda self, key, default=None: options[key])

    plugin = PrepareDistGit.__new__(PrepareDistGit)
    plugin.data = MagicMock(source_dir=tmppath)
    plugin.discover = None

    with expectation:
        PrepareDistGit.go(plugin, guest=guest, logger=root_logger)

    assert installed == passes[:expected_installs]
    assert next(remaining, 'exhausted') == 'exhausted'
