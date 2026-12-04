"""The per-user Inclusion data access grant -- independent of role, see
auth.require_inclusion_access's own docstring for why. An admin does not
automatically see Inclusion data; only a user with
users.can_view_inclusion_data = true does, whatever their role.

require_inclusion_access is unit-tested the same way test_permissions.py
tests require_admin: by monkeypatching pyapp.auth.require_auth to report a
controlled session, since AUTH_MODE is "entra" for the test suite and
require_inclusion_access calls require_auth as a plain Python call, not via
Depends()."""
import pytest
from fastapi import HTTPException

from pyapp import auth as auth_module
from pyapp.auth import require_inclusion_access, require_inclusion_data_officer
from pyapp.routers.users import change_inclusion_access, InclusionAccessInput


def _as(monkeypatch, session: dict):
    def fake_require_auth(request):
        request.state.session = session
        request.state.current_user_id = session["userId"]
        return session

    monkeypatch.setattr(auth_module, "require_auth", fake_require_auth)


def test_admin_without_grant_is_denied(db, request_factory, monkeypatch, admin_user):
    _as(monkeypatch, admin_user)
    with pytest.raises(HTTPException) as exc:
        require_inclusion_access(request_factory())
    assert exc.value.status_code == 403


def test_admin_with_grant_is_allowed(db, request_factory, monkeypatch, admin_user):
    db.execute("UPDATE users SET can_view_inclusion_data = true WHERE id = %s", (admin_user["userId"],))
    _as(monkeypatch, admin_user)
    session = require_inclusion_access(request_factory())
    assert session["userId"] == admin_user["userId"]


def test_tutor_with_grant_is_allowed_despite_role(db, request_factory, monkeypatch, tutor_factory):
    tutor = tutor_factory()
    db.execute("UPDATE users SET can_view_inclusion_data = true WHERE id = %s", (tutor["userId"],))
    _as(monkeypatch, tutor["session"])
    session = require_inclusion_access(request_factory())
    assert session["userId"] == tutor["userId"]


def test_inactive_user_with_grant_is_still_denied(db, request_factory, monkeypatch, admin_user):
    db.execute(
        "UPDATE users SET can_view_inclusion_data = true, active = false WHERE id = %s", (admin_user["userId"],)
    )
    _as(monkeypatch, admin_user)
    with pytest.raises(HTTPException) as exc:
        require_inclusion_access(request_factory())
    assert exc.value.status_code == 403


def test_admin_without_dpo_grant_is_denied_from_changing_access(db, request_factory, monkeypatch, admin_user):
    # Plain admin status is not enough to grant/revoke Inclusion access --
    # only the named Data Protection Officer (is_inclusion_data_officer).
    _as(monkeypatch, admin_user)
    with pytest.raises(HTTPException) as exc:
        require_inclusion_data_officer(request_factory())
    assert exc.value.status_code == 403


def test_dpo_is_allowed_to_change_access(db, request_factory, monkeypatch, admin_user):
    db.execute("UPDATE users SET is_inclusion_data_officer = true WHERE id = %s", (admin_user["userId"],))
    _as(monkeypatch, admin_user)
    session = require_inclusion_data_officer(request_factory())
    assert session["userId"] == admin_user["userId"]


def test_tutor_as_dpo_is_allowed_despite_role(db, request_factory, monkeypatch, tutor_factory):
    tutor = tutor_factory()
    db.execute("UPDATE users SET is_inclusion_data_officer = true WHERE id = %s", (tutor["userId"],))
    _as(monkeypatch, tutor["session"])
    session = require_inclusion_data_officer(request_factory())
    assert session["userId"] == tutor["userId"]


def test_inactive_dpo_is_still_denied(db, request_factory, monkeypatch, admin_user):
    db.execute(
        "UPDATE users SET is_inclusion_data_officer = true, active = false WHERE id = %s", (admin_user["userId"],)
    )
    _as(monkeypatch, admin_user)
    with pytest.raises(HTTPException) as exc:
        require_inclusion_data_officer(request_factory())
    assert exc.value.status_code == 403


class TestChangeInclusionAccess:
    """These call change_inclusion_access directly, so Depends(require_inclusion_data_officer)
    is never evaluated -- the session argument stands in for an already-authorized
    DPO session, same convention test_permissions.py uses for require_admin-gated
    endpoints. Enforcement of who may reach this endpoint is covered above."""

    def test_dpo_can_grant_access(self, db, request_factory, admin_user, tutor_factory):
        tutor = tutor_factory()
        updated = change_inclusion_access(
            tutor["userId"], InclusionAccessInput(canViewInclusionData=True), request_factory(), admin_user
        )
        assert updated["canViewInclusionData"] is True
        db.execute("SELECT can_view_inclusion_data FROM users WHERE id = %s", (tutor["userId"],))
        assert db.fetchone()["can_view_inclusion_data"] is True

    def test_dpo_can_revoke_access(self, db, request_factory, admin_user, tutor_factory):
        tutor = tutor_factory()
        db.execute("UPDATE users SET can_view_inclusion_data = true WHERE id = %s", (tutor["userId"],))
        updated = change_inclusion_access(
            tutor["userId"], InclusionAccessInput(canViewInclusionData=False), request_factory(), admin_user
        )
        assert updated["canViewInclusionData"] is False

    def test_unknown_user_is_404(self, db, request_factory, admin_user):
        with pytest.raises(HTTPException) as exc:
            change_inclusion_access(
                999_999_999, InclusionAccessInput(canViewInclusionData=True), request_factory(), admin_user
            )
        assert exc.value.status_code == 404

    def test_dpo_can_grant_their_own_access(self, db, request_factory, admin_user):
        # Unlike role/active, the grant has no final-active-admin-style
        # self-protection rule -- the DPO can freely toggle their own.
        updated = change_inclusion_access(
            admin_user["userId"], InclusionAccessInput(canViewInclusionData=True), request_factory(), admin_user
        )
        assert updated["canViewInclusionData"] is True
