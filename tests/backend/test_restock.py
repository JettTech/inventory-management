"""
Tests for restocking API endpoints.
"""
from datetime import datetime, timedelta

import pytest

import main


@pytest.fixture(autouse=True)
def clear_restock_orders():
    """Restock orders are stored in a module-level list; reset it around each test."""
    main.restock_orders.clear()
    yield
    main.restock_orders.clear()


def _shortfalls(client):
    """Map SKU -> forecast row for items with a positive shortfall."""
    forecasts = client.get("/api/demand").json()
    return {
        f["item_sku"]: f
        for f in forecasts
        if f["forecasted_demand"] - f["current_demand"] > 0
    }


class TestRestockRecommendations:
    """Test suite for GET /api/restock/recommendations."""

    def test_get_recommendations_structure(self, client):
        """Test the recommendation response structure."""
        response = client.get("/api/restock/recommendations?budget=2000")
        assert response.status_code == 200

        data = response.json()
        for field in ["budget", "lines", "total_cost", "remaining_budget", "max_budget"]:
            assert field in data
        assert isinstance(data["lines"], list)
        assert len(data["lines"]) > 0

        for line in data["lines"]:
            for field in ["sku", "name", "quantity", "unit_cost", "line_total",
                          "lead_time_days", "trend", "partial"]:
                assert field in line
            assert isinstance(line["quantity"], int)
            assert line["quantity"] >= 1
            assert abs(line["line_total"] - line["quantity"] * line["unit_cost"]) < 0.01

    @pytest.mark.parametrize("budget", [100, 1000, 2500, 5000, 8000])
    def test_recommendations_stay_within_budget(self, client, budget):
        """Test that recommended totals never exceed the budget."""
        data = client.get(f"/api/restock/recommendations?budget={budget}").json()

        line_sum = sum(line["line_total"] for line in data["lines"])
        assert data["total_cost"] <= budget + 0.01
        assert abs(data["total_cost"] - line_sum) < 0.01
        assert abs(data["remaining_budget"] - (budget - data["total_cost"])) < 0.01

    def test_recommendations_zero_budget(self, client):
        """Test that a zero budget recommends nothing but still reports max_budget."""
        data = client.get("/api/restock/recommendations?budget=0").json()
        assert data["lines"] == []
        assert data["total_cost"] == 0
        assert data["max_budget"] > 0

    def test_recommendations_negative_budget_rejected(self, client):
        """Test that a negative budget is a validation error."""
        response = client.get("/api/restock/recommendations?budget=-5")
        assert response.status_code == 422

    @pytest.mark.parametrize("budget", ["inf", "nan"])
    def test_recommendations_non_finite_budget_rejected(self, client, budget):
        """Test that inf/nan budgets are a 422, not a 500 from math.floor."""
        response = client.get(f"/api/restock/recommendations?budget={budget}")
        assert response.status_code == 422

    def test_recommendations_exclude_items_without_shortfall(self, client):
        """Test that items whose forecast doesn't exceed current demand are excluded."""
        shortfall_skus = set(_shortfalls(client))
        data = client.get("/api/restock/recommendations?budget=1000000").json()

        for line in data["lines"]:
            assert line["sku"] in shortfall_skus
        # MTR-304 forecasts lower demand than today, so it must never be restocked
        assert "MTR-304" not in {line["sku"] for line in data["lines"]}

    def test_max_budget_covers_all_full_shortfalls(self, client):
        """Test that max_budget buys every full shortfall with nothing partial."""
        shortfalls = _shortfalls(client)
        expected = sum(
            (f["forecasted_demand"] - f["current_demand"]) * f["unit_cost"]
            for f in shortfalls.values()
        )

        max_budget = client.get("/api/restock/recommendations?budget=0").json()["max_budget"]
        assert abs(max_budget - expected) < 0.01

        data = client.get(f"/api/restock/recommendations?budget={max_budget}").json()
        assert {line["sku"] for line in data["lines"]} == set(shortfalls)
        for line in data["lines"]:
            f = shortfalls[line["sku"]]
            assert line["quantity"] == f["forecasted_demand"] - f["current_demand"]
            assert line["partial"] is False

    def test_increasing_trend_items_come_first(self, client):
        """Test that lines are ordered increasing, then stable, then decreasing."""
        priority = {"increasing": 0, "stable": 1, "decreasing": 2}
        data = client.get("/api/restock/recommendations?budget=1000000").json()

        ranks = [priority[line["trend"]] for line in data["lines"]]
        assert ranks == sorted(ranks)

    def test_partial_line_when_budget_runs_out(self, client):
        """Test that a budget smaller than the top item's shortfall buys part of it."""
        data = client.get("/api/restock/recommendations?budget=1000").json()
        first = data["lines"][0]

        assert first["partial"] is True
        shortfalls = _shortfalls(client)
        f = shortfalls[first["sku"]]
        assert first["quantity"] < f["forecasted_demand"] - f["current_demand"]


class TestRestockOrders:
    """Test suite for /api/restock-orders."""

    def test_create_restock_order(self, client):
        """Test submitting a restock order."""
        response = client.post("/api/restock-orders", json={"budget": 3000})
        assert response.status_code == 201

        order = response.json()
        for field in ["id", "order_number", "lines", "total_cost", "budget",
                      "submitted_date", "lead_time_days", "expected_delivery", "status"]:
            assert field in order
        assert order["status"] == "Submitted"
        assert order["order_number"].startswith("RST-")
        assert order["total_cost"] <= 3000

    def test_create_restock_order_matches_recommendation(self, client):
        """Test that the order contains exactly the recommended lines for that budget."""
        rec = client.get("/api/restock/recommendations?budget=3000").json()
        order = client.post("/api/restock-orders", json={"budget": 3000}).json()

        assert order["lines"] == rec["lines"]
        assert abs(order["total_cost"] - rec["total_cost"]) < 0.01

    def test_restock_order_lead_time_calculation(self, client):
        """Test lead time is the slowest line and expected delivery matches it."""
        order = client.post("/api/restock-orders", json={"budget": 1000000}).json()

        assert order["lead_time_days"] == max(l["lead_time_days"] for l in order["lines"])
        submitted = datetime.fromisoformat(order["submitted_date"])
        expected = datetime.fromisoformat(order["expected_delivery"])
        assert expected - submitted == timedelta(days=order["lead_time_days"])

    def test_create_restock_order_budget_too_small(self, client):
        """Test that a budget that buys nothing is rejected with 400."""
        response = client.post("/api/restock-orders", json={"budget": 1})
        assert response.status_code == 400
        assert "detail" in response.json()

    @pytest.mark.parametrize("budget", [0, -100])
    def test_create_restock_order_invalid_budget(self, client, budget):
        """Test that non-positive budgets fail validation."""
        response = client.post("/api/restock-orders", json={"budget": budget})
        assert response.status_code == 422

    def test_get_restock_orders_empty(self, client):
        """Test listing restock orders when none were submitted."""
        response = client.get("/api/restock-orders")
        assert response.status_code == 200
        assert response.json() == []

    def test_get_restock_orders_newest_first(self, client):
        """Test that submitted orders are listed newest first."""
        first = client.post("/api/restock-orders", json={"budget": 500}).json()
        second = client.post("/api/restock-orders", json={"budget": 900}).json()

        data = client.get("/api/restock-orders").json()
        assert [o["order_number"] for o in data] == [
            second["order_number"], first["order_number"]
        ]
