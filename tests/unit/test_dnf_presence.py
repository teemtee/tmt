import subprocess
from types import SimpleNamespace

import pytest

from tmt.package_managers import FileSystemPath, Package
from tmt.package_managers.dnf import Dnf, YumEngine
from tmt.utils import CommandOutput


@pytest.mark.parametrize('arch', ['i686', 'x86_64', 'aarch64', 'noarch', 'armv7hnl', 'armv5tel'])
def test_yum_presence_uses_rpm_query_for_name_arch(arch: str) -> None:
    """
    Fall back to `rpm -q` when `rpm --whatprovides` rejects a name.arch spec.
    """
    engine = YumEngine.__new__(YumEngine)
    installable = Package(f'glibc.{arch}')

    assert str(engine.check_presence(installable)) == (
        f'rpm -q --whatprovides glibc.{arch} >&2 || rpm -q glibc.{arch} >&2 || echo glibc.{arch}'
    )


@pytest.mark.parametrize('arch', ['i686', 'armv7hnl', 'armv5tel'])
def test_yum_install_presence_falls_back_to_rpm_query(arch: str) -> None:
    engine = YumEngine.__new__(YumEngine)
    installable = Package(f'glibc.{arch}')

    assert str(engine._construct_presence_script(installable)) == (
        f'(rpm -q --whatprovides glibc.{arch} >&2 || rpm -q glibc.{arch} >&2)'
    )


def test_yum_presence_keeps_full_nevra_on_rpm_query() -> None:
    engine = YumEngine.__new__(YumEngine)
    installable = Package('glibc-2.12-1.7.el6.i686')

    assert str(engine.check_presence(installable)) == (
        'rpm -q glibc-2.12-1.7.el6.i686 >&2 || echo glibc-2.12-1.7.el6.i686'
    )


@pytest.mark.parametrize('installable', [Package('python3.12'), FileSystemPath('/usr/bin/flock')])
def test_yum_presence_keeps_whatprovides_for_names_and_paths(
    installable: Package | FileSystemPath,
) -> None:
    engine = YumEngine.__new__(YumEngine)

    assert str(engine.check_presence(installable)) == (
        f'rpm -q --whatprovides {installable} >&2 || '
        f'rpm -q {installable} >&2 || echo {installable}'
    )


def test_yum_presence_does_not_report_installed_name_arch_as_missing(
    tmp_path, monkeypatch
) -> None:
    rpm = tmp_path / 'rpm'
    rpm.write_text(
        '#!/bin/sh\n'
        'if [ "$1" = "-q" ] && [ "$2" = "--whatprovides" ]; then exit 1; fi\n'
        'if [ "$1" = "-q" ] && [ "$2" = "glibc.i686" ]; then\n'
        '  echo "glibc-2.12-1.7.el6.i686"\n'
        '  exit 0\n'
        'fi\n'
        'exit 1\n'
    )
    rpm.chmod(0o755)
    monkeypatch.setenv('PATH', str(tmp_path))

    def execute(script) -> CommandOutput:
        result = subprocess.run(
            ['/bin/sh', '-c', str(script)], check=True, capture_output=True, text=True
        )
        return CommandOutput(stdout=result.stdout, stderr=result.stderr)

    manager = SimpleNamespace(
        guest=SimpleNamespace(execute=execute), engine=YumEngine.__new__(YumEngine)
    )
    installable = Package('glibc.i686')

    assert Dnf.check_presence(manager, installable) == {installable: True}
