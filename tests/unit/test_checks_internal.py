import pytest

import tmt.log
from tmt.checks.internal import InternalCheck
from tmt.checks.internal.abort import AbortCheck
from tmt.checks.internal.guest import GuestCheck
from tmt.checks.internal.interrupt import InterruptCheck
from tmt.checks.internal.invocation import InvocationCheck
from tmt.checks.internal.permission import PermissionCheck
from tmt.checks.internal.timeout import TimeoutCheck


@pytest.mark.parametrize(
    ('check_class', 'expected_name'),
    [
        (AbortCheck, 'internal/abort'),
        (GuestCheck, 'internal/guest'),
        (InterruptCheck, 'internal/interrupt'),
        (InvocationCheck, 'internal/invocation'),
        (PermissionCheck, 'internal/permission'),
        (TimeoutCheck, 'internal/timeout'),
    ],
)
def test_internal_check_uses_dataclass_default(
    check_class: type[InternalCheck], expected_name: str, root_logger: tmt.log.Logger
) -> None:
    """
    Internal check implementations are selected through the class, not an instance.
    """
    assert check_class.default('how') == expected_name

    check = check_class.create_internal(root_logger)

    assert check is not None
    assert check.how == expected_name
