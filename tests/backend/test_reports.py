"""
Tests for the reports endpoints honoring the global filter bar.
"""
import pytest

import main


def _expected(warehouse=None, category=None, status=None, month=None):
    return main.filter_by_month(main.apply_filters(main.orders, warehouse, category, status), month)


FILTER_CASES = [
    {},
    {"warehouse": "San Francisco"},
    {"category": "Sensors"},
    {"status": "Delivered"},
    {"month": "2025-01"},
    {"month": "Q2-2025"},
    {"warehouse": "Tokyo", "status": "Shipped", "month": "Q3-2025"},
]


class TestReportsFilters:
    @pytest.mark.parametrize("filters", FILTER_CASES)
    def test_monthly_trends_match_filtered_orders(self, client, filters):
        data = client.get("/api/reports/monthly-trends", params=filters).json()
        expected = _expected(**filters)
        assert sum(m["order_count"] for m in data) == len(expected)
        assert sum(m["revenue"] for m in data) == pytest.approx(sum(o["total_value"] for o in expected), abs=0.05)

    @pytest.mark.parametrize("filters", FILTER_CASES)
    def test_quarterly_matches_monthly(self, client, filters):
        quarterly = client.get("/api/reports/quarterly", params=filters).json()
        monthly = client.get("/api/reports/monthly-trends", params=filters).json()
        assert sum(q["total_orders"] for q in quarterly) == sum(m["order_count"] for m in monthly)
        assert sum(q["total_revenue"] for q in quarterly) == pytest.approx(sum(m["revenue"] for m in monthly), abs=0.05)

    def test_filter_actually_narrows(self, client):
        # Guards against a vacuous pass: the filter must change the result for this data.
        everything = client.get("/api/reports/monthly-trends").json()
        sf = client.get("/api/reports/monthly-trends", params={"warehouse": "San Francisco"}).json()
        assert 0 < sum(m["order_count"] for m in sf) < sum(m["order_count"] for m in everything)

    def test_month_filter_returns_only_that_month(self, client):
        data = client.get("/api/reports/monthly-trends", params={"month": "2025-03"}).json()
        assert [m["month"] for m in data] == ["2025-03"]
        quarters = client.get("/api/reports/quarterly", params={"month": "2025-03"}).json()
        assert [q["quarter"] for q in quarters] == ["Q1-2025"]

    def test_all_means_no_filter(self, client):
        a = client.get("/api/reports/quarterly").json()
        b = client.get("/api/reports/quarterly", params={"warehouse": "all", "category": "all", "status": "all", "month": "all"}).json()
        assert a == b

    def test_revenue_has_no_float_noise(self, client):
        for m in client.get("/api/reports/monthly-trends").json():
            assert m["revenue"] == round(m["revenue"], 2)

    def test_quarter_derived_from_any_year(self):
        assert main._quarter_of("2026-11-02T10:00:00") == "Q4-2026"
        assert main._quarter_of("2025-01-31") == "Q1-2025"
        assert main._quarter_of("") is None
        assert main._quarter_of("2025-13-01") is None

    def test_quarters_sorted_across_years(self, client, monkeypatch):
        monkeypatch.setattr(main, "orders", [
            {"order_date": "2026-01-05", "total_value": 10, "status": "Delivered"},
            {"order_date": "2025-11-05", "total_value": 20, "status": "Shipped"},
        ])
        assert [q["quarter"] for q in client.get("/api/reports/quarterly").json()] == ["Q4-2025", "Q1-2026"]

    def test_monthly_trends_fill_calendar_gaps(self, client):
        # Actuators has no May 2025 orders; May must appear as a zero row so June compares with May.
        months = client.get("/api/reports/monthly-trends", params={"category": "Actuators"}).json()
        keys = [m["month"] for m in months]
        assert "2025-05" in keys
        may = months[keys.index("2025-05")]
        assert may["order_count"] == 0 and may["revenue"] == 0
        assert keys == sorted(keys) and len(keys) == len(set(keys))

    def test_fulfillment_not_reported_under_status_filter(self, client):
        shipped = client.get("/api/reports/quarterly", params={"status": "Shipped"}).json()
        assert shipped and all(q["fulfillment_rate"] is None for q in shipped)
        unfiltered = client.get("/api/reports/quarterly").json()
        assert all(isinstance(q["fulfillment_rate"], float) for q in unfiltered)
