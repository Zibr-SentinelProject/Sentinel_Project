"""Functional tests for /users: only whoever manages the users (the admin) can use these routes."""
from uuid import uuid4

import pytest

from app.models.user import Admin, Analyst, Employee

USER1 = "user1@example.com"
MARTA = "marta@example.com"
ROOT = "root@example.com"


@pytest.mark.parametrize("who", [USER1, MARTA])
def test_employees_and_analysts_get_403_in_every_users_route(client, login, users, who):
    login(who)
    user1 = users.get_by_email(USER1)

    responses = [
        client.get("/users"),
        client.post(f"/users/{user1.id}/role", data={"role": "ADMIN"}),
    ]

    assert [response.status_code for response in responses] == [403, 403]
    assert users.get_by_email("luis@example.com") is None
    assert isinstance(users.get_by_email(USER1), Employee)


def test_without_a_login_the_users_routes_go_to_the_login(client):
    response = client.get("/users")

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")


def test_the_admin_sees_the_list_and_the_users_button(client, login):
    login(ROOT)

    assert "user1@example.com" in client.get("/users").text
    assert 'href="/users"' in client.get("/incidents").text


def test_an_analyst_does_not_see_the_users_button(client, login):
    login(MARTA)

    assert 'href="/users"' not in client.get("/incidents").text


def test_the_admin_changes_a_role(client, login, users):
    login(ROOT)
    user1 = users.get_by_email(USER1)

    client.post(f"/users/{user1.id}/role", data={"role": "ANALYST"})

    assert isinstance(users.get_by_email(USER1), Analyst)


def test_the_admin_cannot_change_their_own_role(client, login, users):
    login(ROOT)
    root = users.get_by_email(ROOT)

    client.post(f"/users/{root.id}/role", data={"role": "EMPLOYEE"})

    assert isinstance(users.get_by_email(ROOT), Admin)


def test_changing_to_an_invalid_role_changes_nothing(client, login, users):
    login(ROOT)
    user1 = users.get_by_email(USER1)

    client.post(f"/users/{user1.id}/role", data={"role": "SUPERUSER"})

    assert isinstance(users.get_by_email(USER1), Employee)


def test_changing_the_role_of_a_missing_user_is_a_404_page_not_a_500(client, login):
    login(ROOT)

    response = client.post(f"/users/{uuid4()}/role", data={"role": "ANALYST"},
                           headers={"Referer": "https://evil.example/"})

    assert response.status_code == 404
    assert "Not found" in response.text
    assert "Location" not in response.headers
