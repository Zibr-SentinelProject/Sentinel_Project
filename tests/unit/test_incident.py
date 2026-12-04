"""Unit tests for the Incident model: its state rules."""
import uuid

import pytest

from app.models.incident import Incident


def make_incident():
    return Incident(uuid.uuid4(), "Phishing", "Correo sospechoso", Incident.HIGH)


def test_new_incident_is_open_and_has_no_analyst():
    incident = make_incident()

    assert incident.state == Incident.OPEN
    assert incident.analyst_id is None


def test_assign_sets_the_analyst():
    incident = make_incident()
    analyst = uuid.uuid4()

    incident.assign(analyst)

    assert incident.analyst_id == analyst


def test_assign_moves_an_open_incident_to_pending():
    incident = make_incident()

    incident.assign(uuid.uuid4())

    assert incident.state == Incident.PENDING


def test_creator_cannot_be_assigned_to_their_own_incident():
    incident = make_incident()

    with pytest.raises(ValueError):
        incident.assign(incident.user_id)


def test_close_sets_state_and_close_date():
    incident = make_incident()

    incident.close()

    assert incident.is_closed()
    assert incident.close_date is not None


def test_a_closed_incident_cannot_be_closed_again_and_keeps_its_date():
    incident = make_incident()
    incident.close()
    first_date = incident.close_date

    with pytest.raises(ValueError):
        incident.close()

    assert incident.close_date == first_date


def test_edit_changes_title_description_and_severity_and_trims_spaces():
    incident = make_incident()

    incident.edit("  Nuevo título 🚨  ", "  Nueva descripción  ", Incident.CRITICAL)

    assert incident.title == "Nuevo título 🚨"
    assert incident.description == "Nueva descripción"
    assert incident.severity == Incident.CRITICAL


@pytest.mark.parametrize("title, description, severity", [
    ("", "d", 1), ("   ", "d", 1), (None, "d", 1), ("a" * 201, "d", 1),
    ("t", "", 1), ("t", "   ", 1), ("t", "d" * 10001, 1),
    ("t", "d", 0), ("t", "d", 5), ("t", "d", "3"), ("t", "d", None),
])
def test_edit_with_an_invalid_value_raises_and_changes_nothing(title, description, severity):
    incident = make_incident()
    before = (incident.title, incident.description, incident.severity)

    with pytest.raises(ValueError):
        incident.edit(title, description, severity)

    assert (incident.title, incident.description, incident.severity) == before


def test_a_closed_incident_cannot_be_edited():
    incident = make_incident()
    incident.close()

    with pytest.raises(ValueError):
        incident.edit("t", "d", 1)
