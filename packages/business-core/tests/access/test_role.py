import pytest
from restaurant.access.public import Permission, PermissionDeniedError, Role, require_permission


def test_owner_may_do_everything():
    for permission in Permission:
        require_permission(Role.OWNER, permission)


@pytest.mark.parametrize(
    ("permission", "allowed"),
    [
        (Permission.MENU_READ, True),
        (Permission.ORDER_READ, True),
        (Permission.ORDER_CREATE, True),
        (Permission.MENU_WRITE, False),
        (Permission.STORE_SETTINGS, False),
    ],
)
def test_staff_permissions(permission, allowed):
    if allowed:
        require_permission(Role.STAFF, permission)
    else:
        with pytest.raises(PermissionDeniedError):
            require_permission(Role.STAFF, permission)


def test_every_permission_is_listed_in_the_staff_table():
    """새 권한을 더하면 직원에게 줄지 위 표에서 정하게 한다. 정하지 않으면 거부된다."""
    assert {p.value for p in Permission} == {
        "menu_read",
        "menu_write",
        "order_read",
        "order_create",
        "store_settings",
    }
