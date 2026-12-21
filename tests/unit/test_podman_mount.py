import shlex

import pytest

from tmt.utils import PrepareError, podman_build_mount, podman_mount


def test_podman_mount_accepts_colon_in_paths() -> None:
    path = '/var/ARTIFACTS/work-nginx:1.26ext1v64d'

    assert podman_mount(path, path, relabel='shared').to_popen() == [
        '--mount',
        f'type=bind,source={path},destination={path},relabel=shared',
    ]


def test_podman_mount_quotes_paths_with_spaces() -> None:
    path = '/var/ARTIFACTS/work dir'

    assert shlex.split(podman_mount(path, path, relabel='private').to_element()) == [
        '--mount',
        f'type=bind,source={path},destination={path},relabel=private',
    ]


def test_podman_mount_rejects_volume_suffix_relabel() -> None:
    with pytest.raises(ValueError, match='Unsupported podman mount relabel mode'):
        podman_mount('/tmp/source', '/tmp/destination', relabel='Z')  # type: ignore[arg-type]


def test_podman_build_mount_uses_mount_when_supported() -> None:
    path = '/var/ARTIFACTS/work-nginx:1.26ext1v64d'

    assert podman_build_mount(path, supports_mount=True) == (
        f'--mount type=bind,source=.,destination={path},relabel=private,rw'
    )


def test_podman_build_mount_keeps_volume_for_older_podman() -> None:
    path = '/var/ARTIFACTS/work-nginx'

    assert podman_build_mount(path, supports_mount=False) == f'-v {path}:{path}:Z'


def test_podman_build_mount_rejects_colon_with_older_podman() -> None:
    with pytest.raises(PrepareError, match='require Podman 6 or newer'):
        podman_build_mount('/var/ARTIFACTS/work-nginx:1.26', supports_mount=False)
