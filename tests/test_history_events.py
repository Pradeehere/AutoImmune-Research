"""history.event_view: the severity of an event, from its kind and body. Pure, no database."""

import pytest

from pipeline.history import event_view


@pytest.mark.parametrize("event, severity", [
    ({"kind": "release.state_changed", "body": {"to": "promoted"}}, "success"),
    ({"kind": "release.state_changed", "body": {"to": "rolled_back"}}, "error"),
    ({"kind": "release.state_changed", "body": {"to": "validating"}}, "info"),
    ({"kind": "release.state_changed", "body": {}}, "info"),                       # no "to": body.get gives None
    ({"kind": "release.state_changed", "body": None}, "info"),
    ({"kind": "release.state_changed", "body": {"to": None}}, "info"),
    ({"kind": "job.progress", "body": {"status": "timeout"}}, "error"),
    ({"kind": "job.progress", "body": {"status": "fail"}}, "warning"),
    ({"kind": "job.progress", "body": {"step": "baseline", "status": "fail"}}, "info"),
    ({"kind": "job.progress", "body": {}}, "info"),
    ({"kind": "job.queued", "body": {"reason": "lease lost"}}, "warning"),
    ({"kind": "job.dead"}, "error"),
    ({"kind": "something.else", "body": {"to": "promoted"}}, "info"),
])
def test_event_severity(event, severity):
    view = event_view(event)
    assert view["severity"] == severity and {k: view[k] for k in event} == event


@pytest.mark.parametrize("event", [
    {"kind": "release.state_changed", "body": {"to": ["promoted"]}},
    {"kind": "job.progress", "body": {"status": {"error": 1}}},
])
def test_a_malformed_body_value_is_info_not_a_crash(event):
    """Regression: a list or dict where a state or status belongs was used as a dict key (TypeError: unhashable type),
    so one malformed event broke the whole job view and the event history page."""
    assert event_view(event)["severity"] == "info"
