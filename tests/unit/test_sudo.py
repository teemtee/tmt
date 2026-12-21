import subprocess

from tmt.utils import sudo_preserve_path


def test_sudo_preserve_path_command() -> None:
    assert str(sudo_preserve_path('./test-wrapper.sh')) == (
        'sudo -E --preserve-env=PATH ./test-wrapper.sh'
    )


def test_sudo_preserve_path_quotes_command(tmp_path, monkeypatch) -> None:
    sudo = tmp_path / 'sudo'
    sudo.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
    sudo.chmod(0o755)
    monkeypatch.setenv('PATH', str(tmp_path))

    result = subprocess.run(
        ['/bin/sh', '-c', str(sudo_preserve_path('./wrapper with spaces.sh'))],
        check=True,
        capture_output=True,
        text=True,
    )

    assert result.stdout.splitlines() == [
        '-E',
        '--preserve-env=PATH',
        './wrapper with spaces.sh',
    ]
