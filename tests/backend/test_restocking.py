"""
Tests for the restocking endpoints: budget-based recommendations and submitted restock orders.
"""
import pytest

import main


@pytest.fixture(autouse=True)
def clear_submitted_orders():
    """Each test starts with no submitted restock orders (they are held in memory)."""
    main.submitted_restock_orders.clear()
    yield
    main.submitted_restock_orders.clear()


def _below_reorder_point():
    return [i for i in main.inventory_items if i["quantity_on_hand"] < i["reorder_point"]]


class TestRestockRecommendations:
    def test_zero_budget_recommends_nothing(self, client):
        data = client.get("/api/restocking/recommendations?budget=0").json()
        assert data["items"] == []
        assert data["total_cost"] == 0

    def test_never_exceeds_budget(self, client):
        for budget in [100, 5000, 20000, 50000, 1_000_000]:
            data = client.get(f"/api/restocking/recommendations?budget={budget}").json()
            assert data["total_cost"] <= budget
            assert sum(i["line_cost"] for i in data["items"]) == pytest.approx(data["total_cost"])
            assert data["remaining_budget"] == pytest.approx(budget - data["total_cost"])

    def test_only_lines_below_reorder_point(self, client):
        data = client.get("/api/restocking/recommendations?budget=1000000").json()
        allowed = {(i["sku"], i["warehouse"]) for i in _below_reorder_point()}
        assert allowed, "fixture data has no line below its reorder point; this test would be vacuous"
        assert {(i["sku"], i["warehouse"]) for i in data["items"]} == allowed

    def test_large_budget_refills_to_twice_reorder_point(self, client):
        data = client.get("/api/restocking/recommendations?budget=1000000").json()
        for item in data["items"]:
            assert item["recommended_quantity"] == 2 * item["reorder_point"] - item["quantity_on_hand"]
        assert data["total_cost"] == pytest.approx(data["max_useful_budget"])

    def test_prices_come_from_inventory(self, client):
        data = client.get("/api/restocking/recommendations?budget=1000000").json()
        cost = {(i["sku"], i["warehouse"]): i["unit_cost"] for i in main.inventory_items}
        for item in data["items"]:
            assert item["unit_cost"] == cost[(item["sku"], item["warehouse"])]
            assert item["line_cost"] == pytest.approx(item["recommended_quantity"] * item["unit_cost"])

    def test_sorted_by_priority(self, client):
        data = client.get("/api/restocking/recommendations?budget=1000000").json()
        scores = [i["priority_score"] for i in data["items"]]
        assert scores == sorted(scores, reverse=True)

    def test_small_budget_buys_partial_line(self, client):
        # Enough for part of the top line only: it must be partial, not skipped.
        top = client.get("/api/restocking/recommendations?budget=1000000").json()["items"][0]
        budget = top["line_cost"] / 2
        data = client.get(f"/api/restocking/recommendations?budget={budget}").json()
        assert data["items"][0]["sku"] == top["sku"]
        assert 0 < data["items"][0]["recommended_quantity"] < top["recommended_quantity"]

    def test_negative_or_missing_budget_rejected(self, client):
        assert client.get("/api/restocking/recommendations?budget=-1").status_code == 422
        assert client.get("/api/restocking/recommendations").status_code == 422


class TestRestockOrders:
    def _order_for(self, client, budget):
        rec = client.get(f"/api/restocking/recommendations?budget={budget}").json()
        lines = [{"sku": i["sku"], "warehouse": i["warehouse"], "quantity": i["recommended_quantity"]} for i in rec["items"]]
        return rec, client.post("/api/restocking/orders", json={"budget": budget, "items": lines})

    def test_place_order_and_list_it(self, client):
        rec, resp = self._order_for(client, 50000)
        assert resp.status_code == 201
        order = resp.json()
        assert order["status"] == "Submitted"
        assert order["total_cost"] == pytest.approx(rec["total_cost"])
        assert order["lead_time_days"] == main.RESTOCK_LEAD_TIME_DAYS
        assert order["expected_delivery"] > order["created_date"]
        listed = client.get("/api/restocking/orders").json()
        assert [o["id"] for o in listed] == [order["id"]]

    def test_newest_order_first(self, client):
        first = self._order_for(client, 20000)[1].json()
        second = self._order_for(client, 20000)[1].json()
        assert [o["id"] for o in client.get("/api/restocking/orders").json()] == [second["id"], first["id"]]

    def test_order_over_budget_rejected(self, client):
        item = _below_reorder_point()[0]
        resp = client.post("/api/restocking/orders", json={
            "budget": item["unit_cost"] * 2 - 0.01,
            "items": [{"sku": item["sku"], "warehouse": item["warehouse"], "quantity": 2}],
        })
        assert resp.status_code == 400
        assert client.get("/api/restocking/orders").json() == []

    def test_client_cannot_set_prices(self, client):
        item = _below_reorder_point()[0]
        resp = client.post("/api/restocking/orders", json={
            "budget": 1_000_000,
            "items": [{"sku": item["sku"], "warehouse": item["warehouse"], "quantity": 1, "unit_cost": 0.01}],
        })
        assert resp.status_code == 201
        assert resp.json()["items"][0]["unit_cost"] == item["unit_cost"]

    def test_unknown_line_rejected(self, client):
        resp = client.post("/api/restocking/orders", json={
            "budget": 1000, "items": [{"sku": "NOPE-000", "warehouse": "Nowhere", "quantity": 1}],
        })
        assert resp.status_code == 404

    @pytest.mark.parametrize("payload", [
        {"budget": 1000, "items": []},
        {"budget": 1000, "items": [{"sku": "TMP-201", "warehouse": "London", "quantity": 0}]},
        {"budget": -5, "items": [{"sku": "TMP-201", "warehouse": "London", "quantity": 1}]},
    ])
    def test_invalid_payloads_rejected(self, client, payload):
        assert client.post("/api/restocking/orders", json=payload).status_code == 422


class TestRestockHardening:
    """Server-side guards found in review: the client cannot widen what may be ordered."""

    def _candidate(self):
        return _below_reorder_point()[0]

    def test_increasing_trend_raises_priority(self, client, monkeypatch):
        # No low-stock SKU is in today's forecast data, so inject one to prove the boost reorders lines.
        rec = client.get("/api/restocking/recommendations?budget=1000000").json()["items"]
        last = rec[-1]
        monkeypatch.setattr(main, "demand_forecasts", [{
            "id": "x", "item_sku": last["sku"], "item_name": last["name"], "current_demand": 1,
            "forecasted_demand": 2, "trend": "increasing", "period": "Next 30 days"}])
        boosted = client.get("/api/restocking/recommendations?budget=1000000").json()["items"]
        assert boosted[0]["sku"] == last["sku"]
        assert boosted[0]["demand_trend"] == "increasing"
        assert boosted[0]["priority_score"] == pytest.approx(last["priority_score"] + main.INCREASING_TREND_BOOST)

    def test_line_not_needing_restock_rejected(self, client):
        healthy = next(i for i in main.inventory_items if i["quantity_on_hand"] >= i["reorder_point"])
        resp = client.post("/api/restocking/orders", json={
            "budget": 1_000_000, "items": [{"sku": healthy["sku"], "warehouse": healthy["warehouse"], "quantity": 1}]})
        assert resp.status_code == 400

    def test_quantity_capped_at_refill(self, client):
        c = self._candidate()
        full = 2 * c["reorder_point"] - c["quantity_on_hand"]
        line = {"sku": c["sku"], "warehouse": c["warehouse"]}
        assert client.post("/api/restocking/orders", json={"budget": 1e8, "items": [{**line, "quantity": full + 1}]}).status_code == 400
        assert client.post("/api/restocking/orders", json={"budget": 1e8, "items": [{**line, "quantity": full}]}).status_code == 201

    def test_duplicate_lines_rejected(self, client):
        c = self._candidate()
        line = {"sku": c["sku"], "warehouse": c["warehouse"], "quantity": 1}
        assert client.post("/api/restocking/orders", json={"budget": 1e6, "items": [line, line]}).status_code == 400

    def test_placed_order_is_not_recommended_again(self, client):
        rec = client.get("/api/restocking/recommendations?budget=1000000").json()
        lines = [{"sku": i["sku"], "warehouse": i["warehouse"], "quantity": i["recommended_quantity"]} for i in rec["items"]]
        assert client.post("/api/restocking/orders", json={"budget": 1e6, "items": lines}).status_code == 201
        after = client.get("/api/restocking/recommendations?budget=1000000").json()
        assert after["items"] == [] and after["max_useful_budget"] == 0
        # ...and the same order cannot simply be placed twice.
        assert client.post("/api/restocking/orders", json={"budget": 1e6, "items": lines}).status_code == 400

    def test_partially_ordered_line_recommends_the_rest(self, client):
        c = self._candidate()
        full = 2 * c["reorder_point"] - c["quantity_on_hand"]
        client.post("/api/restocking/orders", json={"budget": 1e8, "items": [{"sku": c["sku"], "warehouse": c["warehouse"], "quantity": 1}]})
        rec = client.get("/api/restocking/recommendations?budget=1000000").json()["items"]
        line = next(i for i in rec if (i["sku"], i["warehouse"]) == (c["sku"], c["warehouse"]))
        assert line["full_quantity"] == full - 1

    @pytest.mark.parametrize("budget", ["inf", "1e20", "nan"])
    def test_absurd_budget_rejected_not_crashing(self, client, budget):
        assert client.get(f"/api/restocking/recommendations?budget={budget}").status_code == 422

    def test_order_numbers_unique_under_concurrency(self, client):
        from concurrent.futures import ThreadPoolExecutor
        c = self._candidate()
        line = {"sku": c["sku"], "warehouse": c["warehouse"], "quantity": 1}
        with ThreadPoolExecutor(8) as pool:
            codes = list(pool.map(lambda _: client.post("/api/restocking/orders", json={"budget": 1e6, "items": [line]}).status_code, range(8)))
        ids = [o["id"] for o in client.get("/api/restocking/orders").json()]
        # All 8 must succeed (1 unit each, well under the cap), or the uniqueness check is vacuous.
        assert codes == [201] * 8 and len(ids) == 8 and len(set(ids)) == 8

    def test_concurrent_full_refills_cannot_overorder(self, client, monkeypatch):
        # Force both requests to read the remaining quantity before either places its order.
        import threading
        from concurrent.futures import ThreadPoolExecutor
        barrier = threading.Barrier(2, timeout=0.5)
        real = main._on_order_quantities
        def slow_on_order():
            result = real()
            try:
                barrier.wait()
            except threading.BrokenBarrierError:
                pass  # with the lock fixed, the second request cannot get here until the first is done
            return result
        monkeypatch.setattr(main, "_on_order_quantities", slow_on_order)
        c = self._candidate()
        full = 2 * c["reorder_point"] - c["quantity_on_hand"]
        body = {"budget": 1e8, "items": [{"sku": c["sku"], "warehouse": c["warehouse"], "quantity": full}]}
        with ThreadPoolExecutor(2) as pool:
            codes = sorted(pool.map(lambda _: client.post("/api/restocking/orders", json=body).status_code, range(2)))
        assert codes == [201, 400]

    def test_recommendations_honor_warehouse_filter(self, client):
        everything = client.get("/api/restocking/recommendations", params={"budget": 1e6}).json()["items"]
        tokyo = client.get("/api/restocking/recommendations", params={"budget": 1e6, "warehouse": "Tokyo"}).json()["items"]
        assert tokyo and len(tokyo) < len(everything)
        assert {i["warehouse"] for i in tokyo} == {"Tokyo"}
