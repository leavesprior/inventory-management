from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from typing import List, Optional
from pydantic import BaseModel, Field
from datetime import datetime, timedelta
import itertools
import threading
from mock_data import inventory_items, orders, demand_forecasts, backlog_items, spending_summary, monthly_spending, category_spending, recent_transactions, purchase_orders

app = FastAPI(title="Factory Inventory Management System")

# Quarter mapping for date filtering
QUARTER_MAP = {
    'Q1-2025': ['2025-01', '2025-02', '2025-03'],
    'Q2-2025': ['2025-04', '2025-05', '2025-06'],
    'Q3-2025': ['2025-07', '2025-08', '2025-09'],
    'Q4-2025': ['2025-10', '2025-11', '2025-12']
}

def filter_by_month(items: list, month: Optional[str]) -> list:
    """Filter items by month/quarter based on order_date field"""
    if not month or month == 'all':
        return items

    if month.startswith('Q'):
        # Handle quarters
        if month in QUARTER_MAP:
            months = QUARTER_MAP[month]
            return [item for item in items if any(m in item.get('order_date', '') for m in months)]
    else:
        # Direct month match
        return [item for item in items if month in item.get('order_date', '')]

    return items

def apply_filters(items: list, warehouse: Optional[str] = None, category: Optional[str] = None,
                 status: Optional[str] = None) -> list:
    """Apply common filters to a list of items"""
    filtered = items

    if warehouse and warehouse != 'all':
        filtered = [item for item in filtered if item.get('warehouse') == warehouse]

    if category and category != 'all':
        filtered = [item for item in filtered if item.get('category', '').lower() == category.lower()]

    if status and status != 'all':
        filtered = [item for item in filtered if item.get('status', '').lower() == status.lower()]

    return filtered

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Data models
class InventoryItem(BaseModel):
    id: str
    sku: str
    name: str
    category: str
    warehouse: str
    quantity_on_hand: int
    reorder_point: int
    unit_cost: float
    location: str
    last_updated: str

class Order(BaseModel):
    id: str
    order_number: str
    customer: str
    items: List[dict]
    status: str
    order_date: str
    expected_delivery: str
    total_value: float
    actual_delivery: Optional[str] = None
    warehouse: Optional[str] = None
    category: Optional[str] = None

class DemandForecast(BaseModel):
    id: str
    item_sku: str
    item_name: str
    current_demand: int
    forecasted_demand: int
    trend: str
    period: str

class BacklogItem(BaseModel):
    id: str
    order_id: str
    item_sku: str
    item_name: str
    quantity_needed: int
    quantity_available: int
    days_delayed: int
    priority: str
    has_purchase_order: Optional[bool] = False

class PurchaseOrder(BaseModel):
    id: str
    backlog_item_id: str
    supplier_name: str
    quantity: int
    unit_cost: float
    expected_delivery_date: str
    status: str
    created_date: str
    notes: Optional[str] = None

class CreatePurchaseOrderRequest(BaseModel):
    backlog_item_id: str
    supplier_name: str
    quantity: int
    unit_cost: float
    expected_delivery_date: str
    notes: Optional[str] = None

# API endpoints
@app.get("/")
def root():
    return {"message": "Factory Inventory Management System API", "version": "1.0.0"}

@app.get("/api/inventory", response_model=List[InventoryItem])
def get_inventory(
    warehouse: Optional[str] = None,
    category: Optional[str] = None
):
    """Get all inventory items with optional filtering"""
    return apply_filters(inventory_items, warehouse, category)

@app.get("/api/inventory/{item_id}", response_model=InventoryItem)
def get_inventory_item(item_id: str):
    """Get a specific inventory item"""
    item = next((item for item in inventory_items if item["id"] == item_id), None)
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    return item

@app.get("/api/orders", response_model=List[Order])
def get_orders(
    warehouse: Optional[str] = None,
    category: Optional[str] = None,
    status: Optional[str] = None,
    month: Optional[str] = None
):
    """Get all orders with optional filtering"""
    filtered_orders = apply_filters(orders, warehouse, category, status)
    filtered_orders = filter_by_month(filtered_orders, month)
    return filtered_orders

@app.get("/api/orders/{order_id}", response_model=Order)
def get_order(order_id: str):
    """Get a specific order"""
    order = next((order for order in orders if order["id"] == order_id), None)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return order

@app.get("/api/demand", response_model=List[DemandForecast])
def get_demand_forecasts():
    """Get demand forecasts"""
    return demand_forecasts

@app.get("/api/backlog", response_model=List[BacklogItem])
def get_backlog():
    """Get backlog items with purchase order status"""
    # Add has_purchase_order flag to each backlog item
    result = []
    for item in backlog_items:
        item_dict = dict(item)
        # Check if this backlog item has a purchase order
        has_po = any(po["backlog_item_id"] == item["id"] for po in purchase_orders)
        item_dict["has_purchase_order"] = has_po
        result.append(item_dict)
    return result

@app.get("/api/dashboard/summary")
def get_dashboard_summary(
    warehouse: Optional[str] = None,
    category: Optional[str] = None,
    status: Optional[str] = None,
    month: Optional[str] = None
):
    """Get summary statistics for dashboard with optional filtering"""
    # Filter inventory
    filtered_inventory = apply_filters(inventory_items, warehouse, category)

    # Filter orders
    filtered_orders = apply_filters(orders, warehouse, category, status)
    filtered_orders = filter_by_month(filtered_orders, month)

    total_inventory_value = sum(item["quantity_on_hand"] * item["unit_cost"] for item in filtered_inventory)
    low_stock_items = len([item for item in filtered_inventory if item["quantity_on_hand"] <= item["reorder_point"]])
    pending_orders = len([order for order in filtered_orders if order["status"] in ["Processing", "Backordered"]])
    total_backlog_items = len(backlog_items)

    return {
        "total_inventory_value": round(total_inventory_value, 2),
        "low_stock_items": low_stock_items,
        "pending_orders": pending_orders,
        "total_backlog_items": total_backlog_items,
        "total_orders_value": sum(order["total_value"] for order in filtered_orders)
    }

@app.get("/api/spending/summary")
def get_spending_summary():
    """Get spending summary statistics"""
    return spending_summary

@app.get("/api/spending/monthly")
def get_monthly_spending():
    """Get monthly spending breakdown"""
    return monthly_spending

@app.get("/api/spending/categories")
def get_category_spending():
    """Get spending by category"""
    return category_spending

@app.get("/api/spending/transactions")
def get_recent_transactions():
    """Get recent transactions"""
    return recent_transactions

def _filtered_report_orders(warehouse, category, status, month) -> list:
    """Orders after the same global filters every other page uses."""
    return filter_by_month(apply_filters(orders, warehouse, category, status), month)


def _quarter_of(order_date: str) -> Optional[str]:
    """'2025-05-14T..' -> 'Q2-2025'. Derived from the date, so any year works, not only 2025."""
    try:
        year, month = int(order_date[:4]), int(order_date[5:7])
    except (ValueError, TypeError):
        return None
    if not 1 <= month <= 12:
        return None
    return f"Q{(month - 1) // 3 + 1}-{year}"


@app.get("/api/reports/quarterly")
def get_quarterly_reports(
    warehouse: Optional[str] = None,
    category: Optional[str] = None,
    status: Optional[str] = None,
    month: Optional[str] = None
):
    """Quarterly performance (orders, revenue, average order value, fulfillment rate), honoring the global filters."""
    status_filtered = bool(status) and status != 'all'
    quarters = {}
    for order in _filtered_report_orders(warehouse, category, status, month):
        quarter = _quarter_of(order.get('order_date', ''))
        if quarter is None:
            continue
        q = quarters.setdefault(quarter, {'quarter': quarter, 'total_orders': 0, 'total_revenue': 0.0, 'delivered_orders': 0})
        q['total_orders'] += 1
        q['total_revenue'] += order.get('total_value', 0)
        if order.get('status') == 'Delivered':
            q['delivered_orders'] += 1

    result = []
    for q in quarters.values():
        q['total_revenue'] = round(q['total_revenue'], 2)
        q['avg_order_value'] = round(q['total_revenue'] / q['total_orders'], 2)
        # With a status filter, every order shares that status, so the rate would be a tautology (0% or 100%).
        q['fulfillment_rate'] = None if status_filtered else round(q['delivered_orders'] / q['total_orders'] * 100, 1)
        result.append(q)
    # 'Q1-2025' does not sort by time across years, so sort on (year, quarter number).
    result.sort(key=lambda q: (int(q['quarter'][3:]), int(q['quarter'][1])))
    return result


@app.get("/api/reports/monthly-trends")
def get_monthly_trends(
    warehouse: Optional[str] = None,
    category: Optional[str] = None,
    status: Optional[str] = None,
    month: Optional[str] = None
):
    """Month-by-month orders and revenue, honoring the global filters."""
    months = {}
    for order in _filtered_report_orders(warehouse, category, status, month):
        order_date = order.get('order_date', '')
        if len(order_date) < 7:
            continue
        key = order_date[:7]  # YYYY-MM
        m = months.setdefault(key, {'month': key, 'order_count': 0, 'revenue': 0.0, 'delivered_count': 0})
        m['order_count'] += 1
        m['revenue'] += order.get('total_value', 0)
        if order.get('status') == 'Delivered':
            m['delivered_count'] += 1
    # A filter can leave months with no orders. Fill those gaps with zero rows so month-over-month
    # compares calendar neighbours (June vs May), not just adjacent rows (June vs April).
    if months:
        first, last = min(months), max(months)
        year, mon = int(first[:4]), int(first[5:7])
        while f"{year:04d}-{mon:02d}" < last:
            mon += 1
            if mon > 12:
                year, mon = year + 1, 1
            key = f"{year:04d}-{mon:02d}"
            months.setdefault(key, {'month': key, 'order_count': 0, 'revenue': 0.0, 'delivered_count': 0})
    result = sorted(months.values(), key=lambda m: m['month'])
    for m in result:
        m['revenue'] = round(m['revenue'], 2)  # summing floats leaves noise like 1234.5000000001
    return result


# ---------------------------------------------------------------------------
# Restocking: budget-based restock recommendations and submitted restock orders
# ---------------------------------------------------------------------------
# Pricing comes from inventory, because inventory is the only data with unit costs:
# 8 of the 9 demand-forecast SKUs have no price anywhere in the data. The forecast is
# used only to raise the priority of a SKU whose demand trend is "increasing".
RESTOCK_TARGET_MULTIPLIER = 2   # restock a line up to 2x its reorder point
RESTOCK_LEAD_TIME_DAYS = 14     # assumed supplier lead time; no supplier data exists
INCREASING_TREND_BOOST = 0.5    # added to the priority score when forecast demand is rising
MAX_RESTOCK_BUDGET = 1_000_000_000  # sanity cap; also rejects inf, which would overflow the quantity math

# Submitted restock orders live in memory, like the rest of this demo's data.
submitted_restock_orders: List[dict] = []
# Order numbers come from a counter under a lock: FastAPI runs sync handlers on a thread pool,
# so len()+1 could hand two concurrent requests the same number.
_restock_order_counter = itertools.count(1)
_restock_order_lock = threading.Lock()


class RestockRecommendation(BaseModel):
    sku: str
    name: str
    category: str
    warehouse: str
    quantity_on_hand: int
    reorder_point: int
    unit_cost: float
    recommended_quantity: int
    full_quantity: int
    line_cost: float
    priority_score: float
    demand_trend: Optional[str] = None


class RestockRecommendationResponse(BaseModel):
    budget: float
    total_cost: float
    remaining_budget: float
    max_useful_budget: float
    items: List[RestockRecommendation]


class RestockOrderLine(BaseModel):
    sku: str
    warehouse: str
    quantity: int = Field(gt=0)


class CreateRestockOrderRequest(BaseModel):
    budget: float = Field(ge=0, le=MAX_RESTOCK_BUDGET)
    items: List[RestockOrderLine] = Field(min_length=1)


class RestockOrder(BaseModel):
    id: str
    order_number: str
    status: str
    created_date: str
    expected_delivery: str
    lead_time_days: int
    budget: float
    total_cost: float
    items: List[dict]


def _on_order_quantities() -> dict:
    """Units already ordered in submitted restock orders, per (sku, warehouse)."""
    on_order: dict = {}
    for order in submitted_restock_orders:
        for line in order["items"]:
            key = (line["sku"], line["warehouse"])
            on_order[key] = on_order.get(key, 0) + line["quantity"]
    return on_order


def _restock_candidates(warehouse: Optional[str] = None, category: Optional[str] = None) -> List[dict]:
    """Inventory lines below their reorder point, with the quantity and cost to refill them, most urgent first.

    Units already on order count toward the refill, so a placed order is not recommended again.
    """
    trend_by_sku = {f["item_sku"]: f["trend"] for f in demand_forecasts}
    on_order = _on_order_quantities()
    candidates = []
    for item in apply_filters(inventory_items, warehouse, category):
        if item["quantity_on_hand"] >= item["reorder_point"]:
            continue
        quantity = (RESTOCK_TARGET_MULTIPLIER * item["reorder_point"] - item["quantity_on_hand"]
                    - on_order.get((item["sku"], item["warehouse"]), 0))
        if quantity <= 0:
            continue
        trend = trend_by_sku.get(item["sku"])
        # Shortfall ratio: 0 when exactly at the reorder point, 1 when out of stock.
        score = 1 - item["quantity_on_hand"] / item["reorder_point"]
        if trend == "increasing":
            score += INCREASING_TREND_BOOST
        candidates.append({**item, "full_quantity": quantity, "priority_score": round(score, 4), "demand_trend": trend})
    # Highest priority first; ties go to the cheaper line so more lines fit the budget.
    candidates.sort(key=lambda c: (-c["priority_score"], c["full_quantity"] * c["unit_cost"]))
    return candidates


@app.get("/api/restocking/recommendations", response_model=RestockRecommendationResponse)
def get_restock_recommendations(
    budget: float = Query(..., ge=0, le=MAX_RESTOCK_BUDGET),
    warehouse: Optional[str] = None,
    category: Optional[str] = None,
):
    """Greedy fill of the budget by priority. A line that does not fit whole gets the units the rest of the budget buys.

    Honors the global warehouse and category filters, like the Inventory page.
    """
    candidates = _restock_candidates(warehouse, category)
    remaining = budget
    picks = []
    for c in candidates:
        affordable = int(remaining // c["unit_cost"])
        quantity = min(c["full_quantity"], affordable)
        if quantity <= 0:
            continue
        cost = round(quantity * c["unit_cost"], 2)
        remaining = round(remaining - cost, 2)
        picks.append(RestockRecommendation(
            sku=c["sku"], name=c["name"], category=c["category"], warehouse=c["warehouse"],
            quantity_on_hand=c["quantity_on_hand"], reorder_point=c["reorder_point"], unit_cost=c["unit_cost"],
            recommended_quantity=quantity, full_quantity=c["full_quantity"], line_cost=cost, priority_score=c["priority_score"],
            demand_trend=c["demand_trend"],
        ))
    max_useful = round(sum(c["full_quantity"] * c["unit_cost"] for c in candidates), 2)
    return RestockRecommendationResponse(
        budget=budget, total_cost=round(budget - remaining, 2), remaining_budget=remaining,
        max_useful_budget=max_useful, items=picks,
    )


@app.post("/api/restocking/orders", response_model=RestockOrder, status_code=201)
def create_restock_order(request: CreateRestockOrderRequest):
    """Submit a restock order. Prices, eligible lines and quantity limits come from the server, never the client.

    Every line must be a current restock candidate, at most its remaining refill quantity, and listed once.
    """
    # Validation and the append run under one lock: otherwise two concurrent orders can both read the
    # same remaining quantity and together order more than the refill (found in review, PR #1).
    with _restock_order_lock:
        return _validate_and_place_restock_order(request)


def _validate_and_place_restock_order(request: CreateRestockOrderRequest) -> dict:
    """Caller must hold _restock_order_lock."""
    index = {(i["sku"], i["warehouse"]): i for i in inventory_items}
    allowed = {(c["sku"], c["warehouse"]): c["full_quantity"] for c in _restock_candidates()}
    seen = set()
    lines, total = [], 0.0
    for line in request.items:
        key = (line.sku, line.warehouse)
        item = index.get(key)
        if item is None:
            raise HTTPException(status_code=404, detail=f"Unknown inventory line {line.sku} @ {line.warehouse}")
        if key in seen:
            raise HTTPException(status_code=400, detail=f"Line {line.sku} @ {line.warehouse} is listed twice")
        seen.add(key)
        if key not in allowed:
            raise HTTPException(status_code=400, detail=f"{line.sku} @ {line.warehouse} does not need restocking")
        if line.quantity > allowed[key]:
            raise HTTPException(status_code=400, detail=f"{line.sku} @ {line.warehouse}: at most {allowed[key]} units can be ordered")
        cost = round(line.quantity * item["unit_cost"], 2)
        total = round(total + cost, 2)
        lines.append({"sku": item["sku"], "name": item["name"], "warehouse": item["warehouse"],
                      "quantity": line.quantity, "unit_cost": item["unit_cost"], "line_cost": cost})
    if total > request.budget:
        raise HTTPException(status_code=400, detail=f"Order total {total} exceeds budget {request.budget}")
    now = datetime.now()
    number = next(_restock_order_counter)
    order = {
        "id": f"RST-{number}", "order_number": f"RST-{now:%Y}-{number:04d}", "status": "Submitted",
        "created_date": now.isoformat(timespec="seconds"),
        "expected_delivery": (now + timedelta(days=RESTOCK_LEAD_TIME_DAYS)).isoformat(timespec="seconds"),
        "lead_time_days": RESTOCK_LEAD_TIME_DAYS, "budget": request.budget, "total_cost": total, "items": lines,
    }
    submitted_restock_orders.append(order)
    return order


@app.get("/api/restocking/orders", response_model=List[RestockOrder])
def get_restock_orders():
    """Submitted restock orders, newest first."""
    return list(reversed(submitted_restock_orders))

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
