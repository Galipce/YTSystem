import pytest

from shared.vidpulse_client import VidPulseClient


def test_report_url_builds_from_base():
    client = VidPulseClient(base_url="http://example.com:8001")
    assert client.report_url("abc-123") == "http://example.com:8001/v1/analyses/abc-123/report"


def test_base_url_strips_trailing_slash():
    client = VidPulseClient(base_url="http://example.com:8001/")
    assert client.report_url("x") == "http://example.com:8001/v1/analyses/x/report"


@pytest.mark.asyncio
async def test_wait_for_analysis_returns_immediately_when_already_terminal(monkeypatch):
    client = VidPulseClient(base_url="http://example.com:8001")

    async def fake_get_analysis(analysis_id):
        return {"id": analysis_id, "status": "done", "pulse_score": 80.1}

    client.get_analysis = fake_get_analysis
    result = await client.wait_for_analysis("abc", poll_interval_s=1, timeout_s=5)
    assert result["status"] == "done"
    assert result["pulse_score"] == 80.1


@pytest.mark.asyncio
async def test_wait_for_analysis_times_out(monkeypatch):
    client = VidPulseClient(base_url="http://example.com:8001")

    async def fake_get_analysis(analysis_id):
        return {"id": analysis_id, "status": "running"}

    client.get_analysis = fake_get_analysis
    with pytest.raises(TimeoutError):
        await client.wait_for_analysis("abc", poll_interval_s=1, timeout_s=2)
