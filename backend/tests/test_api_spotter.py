import pytest

import app.api.spotter
from app.agents.output import DistributionSegment, SpotterOutput, OriginOutput, ViralityOutput
from app.db.models import SpotterRun, User


# Helper to create a dummy SpotterOutput
def create_dummy_output():
    return SpotterOutput(
        origin=OriginOutput(prediction="AI-generated", confidence=0.9, signals=["signal1"]),
        virality=ViralityOutput(score=50, drivers=["driver1"]),
        distribution=[
            DistributionSegment(segment="seg1", platforms=["plat1"], reaction="share"),
            DistributionSegment(segment="seg2", platforms=["plat2"], reaction="ignore")
        ],
        explanation="Test explanation"
    )

@pytest.fixture
def mock_run_spotter(monkeypatch):
    async def mock_run(content: str, *args, **kwargs):
        return create_dummy_output()
    monkeypatch.setattr(app.api.spotter, "run_spotter", mock_run)

@pytest.fixture
def mock_spotter_video(monkeypatch):
    async def mock_run(upload_id: str, *args, **kwargs):
        return create_dummy_output()
    monkeypatch.setattr(app.api.spotter, "spotter_video_workflow", mock_run)

def test_spotter_text_no_user(client, mock_run_spotter):
    response = client.post("/spotter", json={"content": "test text"})
    assert response.status_code == 200
    data = response.json()
    assert data["origin"]["prediction"] == "AI-generated"

def test_spotter_text_with_user(client, db_session, mock_run_spotter):
    # create a user first
    user = User(username="testuser_spotter")
    db_session.add(user)
    db_session.commit()

    response = client.post("/spotter", json={"content": "test text", "user_uuid": user.uuid})
    assert response.status_code == 200
    data = response.json()
    assert data["run_id"] is not None

    # query db to see if it's stored
    run = db_session.query(SpotterRun).filter_by(id=data["run_id"]).first()
    assert run is not None
    assert run.user_uuid == user.uuid

def test_spotter_text_cached(client, db_session, mock_run_spotter):
    user = User(username="testuser_cache")
    db_session.add(user)
    db_session.commit()

    # First request
    resp1 = client.post("/spotter", json={"content": "test text cache", "user_uuid": user.uuid})
    assert resp1.status_code == 200
    run_id1 = resp1.json()["run_id"]

    # Second request with same content should return cached result
    resp2 = client.post("/spotter", json={"content": "test text cache", "user_uuid": user.uuid})
    assert resp2.status_code == 200
    assert resp2.json()["run_id"] == run_id1

def test_spotter_text_invalid_user(client):
    response = client.post("/spotter", json={"content": "test text", "user_uuid": "invalid-uuid"})
    assert response.status_code == 404

def test_get_history(client, db_session, mock_run_spotter):
    user = User(username="testuser_history")
    db_session.add(user)
    db_session.commit()

    # generate a run
    client.post("/spotter", json={"content": "test history text", "user_uuid": user.uuid})

    response = client.get(f"/spotter/history?user_uuid={user.uuid}")
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["input_preview"] == "test history text"
    assert "output" in data[0]

def test_spotter_video(client, mock_spotter_video):
    response = client.post("/spotter/video", json={"upload_id": "test_upload_id"})
    assert response.status_code == 200
    data = response.json()
    assert data["origin"]["prediction"] == "AI-generated"
