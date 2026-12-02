from typing import Any

import pytest

import tmt.cli
import tmt.cli.trying
import tmt.log
import tmt.steps.execute
import tmt.trying
from tmt.utils import Path


@pytest.mark.parametrize(
    ('params', 'expected'),
    [
        (
            {'image_and_how': ('fedora@virtual',), 'arch': None},
            {'image': 'fedora', 'how': 'virtual'},
        ),
        (
            {'image_and_how': ('fedora@virtual',), 'arch': 'aarch64'},
            {'image': 'fedora', 'how': 'virtual', 'arch': 'aarch64'},
        ),
        (
            {'image_and_how': ('@local',), 'arch': None},
            {'how': 'local'},
        ),
        (
            {'image_and_how': (), 'arch': 'aarch64'},
            {'arch': 'aarch64'},
        ),
    ],
)
def test_options_arch(params: dict[str, Any], expected: dict[str, Any]):
    assert tmt.cli.trying._construct_trying_provision_options(params) == expected


@pytest.mark.parametrize(
    ('directory', 'expected'),
    [
        ('tests/foo-bar', ['/tests/foo-bar']),
        ('tests/foo-(bar)', ['/tests/foo-(bar)']),
        ('tests/foo+bar', ['/tests/foo+bar']),
        ('tests/foo.bar', ['/tests/foo.bar']),
        (
            '.',
            [
                '/tests/foo-(bar)',
                '/tests/foo+bar',
                '/tests/foo-bar',
                '/tests/foo.bar',
                '/tests/fooXbar',
            ],
        ),
    ],
    ids=['plain', 'parentheses', 'plus', 'dot', 'tree-root'],
)
def test_check_tests_escapes_directory(
    directory: str,
    expected: list[str],
    tmppath: Path,
    root_logger: tmt.log.Logger,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    Tests under the current directory are selected by its literal path
    """

    # Do not leak the test name filter and the interactive mode into
    # other tests, e.g. those running in the same xdist worker.
    monkeypatch.setattr(tmt.Test, 'cli_invocation', None)
    monkeypatch.setattr(tmt.steps.execute.Execute, 'cli_invocation', None)
    monkeypatch.setattr(tmt.steps.execute.Execute, 'cli_invocations', [])

    # No `--test` option given, tests are selected by the directory
    monkeypatch.setattr(
        tmt.trying.Try,
        'cli_invocation',
        tmt.cli.CliInvocation.from_options({'test': (), 'image_and_how': ()}),
    )

    (tmppath / '.fmf').mkdir()
    (tmppath / '.fmf' / 'version').write_text('1\n')

    # Sibling directories whose names would match the unescaped path
    # as a regular expression, i.e. `foo-bar` for `foo-(bar)`.
    for name in ('foo-bar', 'foo-(bar)', 'foo+bar', 'foo.bar', 'fooXbar'):
        (tmppath / 'tests' / name).mkdir(parents=True)
        (tmppath / 'tests' / name / 'main.fmf').write_text('test: "true"\n')

    tree = tmt.Tree(path=tmppath, logger=root_logger)
    trying = tmt.trying.Try(tree=tree, logger=root_logger)

    trying.check_tests(directory=tmppath / directory)

    assert sorted(test.name for test in trying.tests) == sorted(expected)
