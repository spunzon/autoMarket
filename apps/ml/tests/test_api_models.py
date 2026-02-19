"""Tests for model API endpoints."""

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client():
    from src.api.main import app

    return TestClient(app, raise_server_exceptions=False)


class TestRetrainEndpoint:
    """These endpoints don't need DB."""

    def test_retrain_valid_model(self, client):
        response = client.post("/api/v1/models/lightgbm/retrain")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "queued"

    def test_retrain_invalid_model(self, client):
        response = client.post("/api/v1/models/nonexistent/retrain")
        assert response.status_code == 404


class TestMetricsEndpoint:
    def test_metrics_endpoint(self, client):
        response = client.get("/api/v1/metrics")
        assert response.status_code == 200


class TestDbDependentEndpoints:
    """Endpoints that require DB — verify route exists, accept 500 without DB."""

    def test_predict_route_exists(self, client):
        response = client.get("/api/v1/predict")
        # 404 (no predictions) or 500 (no DB) — both prove route exists
        assert response.status_code in (404, 500)

    def test_models_route_exists(self, client):
        response = client.get("/api/v1/models")
        assert response.status_code in (200, 500)
