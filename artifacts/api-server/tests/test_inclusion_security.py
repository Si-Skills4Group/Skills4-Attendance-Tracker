"""Every /api/inclusion/* route is gated by require_inclusion_access -- a
real 403 over HTTP for a caller who has not been granted access, not just a
frontend route guard, and regardless of role (even an admin is denied
without the explicit per-user grant). See test_permissions.py's own
docstring for why monkeypatching pyapp.auth.require_auth (rather than
FastAPI's dependency_overrides) is the right way to unit/HTTP-test an
auth-dependency function that is called as a plain Python call."""
from pyapp import auth as auth_module


def _as(monkeypatch, user_id: int, role: str = "admin"):
    session = {"userId": user_id, "role": role, "tutorId": None}

    def fake_require_auth(request):
        request.state.session = session
        request.state.current_user_id = user_id
        return session

    monkeypatch.setattr(auth_module, "require_auth", fake_require_auth)


class TestWithoutGrantEveryRouteIsDenied:
    """A nonexistent user id is enough to prove the dependency is wired on
    every route -- require_inclusion_access 403s on "no row found" the same
    way it 403s on "row found but canViewInclusionData is false"."""

    def test_list_concerns(self, client, monkeypatch):
        _as(monkeypatch, 999_999_999)
        assert client.get("/api/inclusion/concerns").status_code == 403

    def test_get_concern(self, client, monkeypatch):
        _as(monkeypatch, 999_999_999)
        assert client.get("/api/inclusion/concerns/1").status_code == 403

    def test_list_concern_actions(self, client, monkeypatch):
        _as(monkeypatch, 999_999_999)
        assert client.get("/api/inclusion/concerns/1/actions").status_code == 403

    def test_list_application_barriers(self, client, monkeypatch):
        _as(monkeypatch, 999_999_999)
        assert client.get("/api/inclusion/application-barriers").status_code == 403


def test_admin_without_grant_is_still_denied(client, monkeypatch, admin_user):
    _as(monkeypatch, admin_user["userId"], role="admin")
    assert client.get("/api/inclusion/concerns").status_code == 403


def test_granted_tutor_can_list_concerns(client, monkeypatch, db, tutor_factory):
    tutor = tutor_factory()
    db.execute("UPDATE users SET can_view_inclusion_data = true WHERE id = %s", (tutor["userId"],))
    _as(monkeypatch, tutor["userId"], role="tutor")
    assert client.get("/api/inclusion/concerns").status_code == 200


def test_missing_bearer_token_is_401_not_403(client):
    # AUTH_MODE is "entra" for the test suite -- with require_auth
    # un-monkeypatched, no Authorization header at all must fail at the
    # authentication layer, before require_inclusion_access's own grant
    # check ever runs.
    assert client.get("/api/inclusion/concerns").status_code == 401
