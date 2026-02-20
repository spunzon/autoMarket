"""Tests for the data health API endpoint."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from src.api.main import app


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


class TestDataHealthEndpoint:
    def test_empty_health_table_returns_unknown(self, client: TestClient) -> None:
        with (
            patch("src.api.routes.data_health.get_all_health", return_value=[]),
            patch(
                "src.api.routes.data_health.get_feature_stats",
                return_value={"total": 0, "latest_at": None},
            ),
        ):
            resp = client.get("/api/v1/data-health")
            assert resp.status_code == 200
            data = resp.json()
            assert data["overall_status"] == "unknown"
            assert data["sources"] == []
            assert data["feature_count"] == 0

    def test_all_healthy_returns_healthy(self, client: TestClient) -> None:
        mock_rows = []
        for name in ["btc_klines_1h", "btc_klines_5m", "funding"]:
            row = MagicMock()
            row.source = name
            row.status = "healthy"
            row.last_success_at = None
            row.last_check_at = None
            row.total_records = 100
            row.gap_count = 0
            row.details = {}
            mock_rows.append(row)

        with (
            patch("src.api.routes.data_health.get_all_health", return_value=mock_rows),
            patch(
                "src.api.routes.data_health.get_feature_stats",
                return_value={"total": 500, "latest_at": None},
            ),
        ):
            resp = client.get("/api/v1/data-health")
            assert resp.status_code == 200
            data = resp.json()
            assert data["overall_status"] == "healthy"
            assert len(data["sources"]) == 3

    def test_critical_source_stale_returns_unhealthy(self, client: TestClient) -> None:
        mock_rows = []
        for name, status in [
            ("btc_klines_1h", "stale"),
            ("btc_klines_5m", "healthy"),
        ]:
            row = MagicMock()
            row.source = name
            row.status = status
            row.last_success_at = None
            row.last_check_at = None
            row.total_records = 100
            row.gap_count = 0
            row.details = {}
            mock_rows.append(row)

        with (
            patch("src.api.routes.data_health.get_all_health", return_value=mock_rows),
            patch(
                "src.api.routes.data_health.get_feature_stats",
                return_value={"total": 0, "latest_at": None},
            ),
        ):
            resp = client.get("/api/v1/data-health")
            data = resp.json()
            assert data["overall_status"] == "unhealthy"

    def test_non_critical_gap_returns_degraded(self, client: TestClient) -> None:
        mock_rows = []
        for name, status in [
            ("btc_klines_1h", "healthy"),
            ("btc_klines_5m", "healthy"),
            ("google_trends", "gaps_detected"),
        ]:
            row = MagicMock()
            row.source = name
            row.status = status
            row.last_success_at = None
            row.last_check_at = None
            row.total_records = 100
            row.gap_count = 5 if status == "gaps_detected" else 0
            row.details = {}
            mock_rows.append(row)

        with (
            patch("src.api.routes.data_health.get_all_health", return_value=mock_rows),
            patch(
                "src.api.routes.data_health.get_feature_stats",
                return_value={"total": 0, "latest_at": None},
            ),
        ):
            resp = client.get("/api/v1/data-health")
            data = resp.json()
            assert data["overall_status"] == "degraded"
