"""R1: SQL injection in the search page. The whole chain runs: route, service and real repository."""
import pytest

from app.repositories.incident_repo import escape_like

PAYLOADS = [
    "' OR 1=1 --",
    "'; DROP TABLE incident; --",
    ") UNION SELECT password FROM user -- ",
]


def searches(database):
    """The (query, parameters) of the incident searches that reached the database."""
    return [(query, params) for query, params in database.calls if "FROM incident i" in query]


@pytest.mark.parametrize("payload", PAYLOADS)
def test_the_search_text_travels_as_a_parameter(logged_sql_client, database, payload):
    logged_sql_client.get("/incidents", query_string={"q": payload})

    query, params = searches(database)[0]
    assert payload not in query
    assert "%" + escape_like(payload) + "%" in params
    # An employee stays limited to their own incidents: the payload cannot widen the search.
    assert "i.user_id = %s" in query


@pytest.mark.parametrize("field", ["severity", "state", "date_from", "date_to"])
@pytest.mark.parametrize("payload", PAYLOADS)
def test_a_payload_in_a_filter_never_reaches_the_database(logged_sql_client, database, field, payload):
    response = logged_sql_client.get("/incidents", query_string={field: payload})

    assert response.status_code == 200
    assert searches(database) == []


@pytest.mark.parametrize("field", ["sort", "dir"])
@pytest.mark.parametrize("payload", PAYLOADS)
def test_a_payload_in_the_order_is_replaced_by_the_default(logged_sql_client, database, field, payload):
    logged_sql_client.get("/incidents", query_string={field: payload})

    query, _ = searches(database)[0]
    assert payload.upper() not in query.upper()
    assert "ORDER BY i.open_date DESC" in query


@pytest.mark.parametrize("payload", PAYLOADS)
def test_a_payload_in_the_severity_cookie_never_reaches_the_database(logged_sql_client, database, payload):
    logged_sql_client.set_cookie("default_severity", payload)

    response = logged_sql_client.get("/incidents")

    assert response.status_code == 200
    assert payload not in database.sql_text()
    assert searches(database) == []


def test_a_payload_instead_of_an_incident_id_is_not_even_a_route(logged_sql_client, database):
    response = logged_sql_client.get("/incidents/1' OR '1'='1")

    assert response.status_code == 404
    assert "OR" not in str(database.all_parameters())
