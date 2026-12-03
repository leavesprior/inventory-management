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

@app.get("/api/reports/quarterly")
def get_quarterly_reports():
    """Get quarterly performance reports"""
    # Calculate quarterly statistics from orders
    quarters = {}

    for order in orders:
        order_date = order.get('order_date', '')
        # Determine quarter
        if '2025-01' in order_date or '2025-02' in order_date or '2025-03' in order_date:
            quarter = 'Q1-2025'
        elif '2025-04' in order_date or '2025-05' in order_date or '2025-06' in order_date:
            quarter = 'Q2-2025'
        elif '2025-07' in order_date or '2025-08' in order_date or '2025-09' in order_date:
            quarter = 'Q3-2025'
        elif '2025-10' in order_date or '2025-11' in order_date or '2025-12' in order_date:
            quarter = 'Q4-2025'
        else:
            continue

        if quarter not in quarters:
            quarters[quarter] = {
                'quarter': quarter,
                'total_orders': 0,
                'total_revenue': 0,
                'delivered_orders': 0,
                'avg_order_value': 0
            }

        quarters[quarter]['total_orders'] += 1
        quarters[quarter]['total_revenue'] += order.get('total_value', 0)
        if order.get('status') == 'Delivered':
            quarters[quarter]['delivered_orders'] += 1

    # Calculate averages and fulfillment rate
    result = []
    for q, data in quarters.items():
        if data['total_orders'] > 0:
            data['avg_order_value'] = round(data['total_revenue'] / data['total_orders'], 2)
            data['fulfillment_rate'] = round((data['delivered_orders'] / data['total_orders']) * 100, 1)
        result.append(data)

    # Sort by quarter
    result.sort(key=lambda x: x['quarter'])
    return result

@app.get("/api/reports/monthly-trends")
def get_monthly_trends():
    """Get month-over-month trends"""
    months = {}

    for order in orders:
        order_date = order.get('order_date', '')
        if not order_date:
            continue

        # Extract month (format: YYYY-MM-DD)
        month = order_date[:7]  # Gets YYYY-MM

        if month not in months:
            months[month] = {
                'month': month,
                'order_count': 0,
                'revenue': 0,
                'delivered_count': 0
            }

        months[month]['order_count'] += 1
        months[month]['revenue'] += order.get('total_value', 0)
        if order.get('status') == 'Delivered':
            months[month]['delivered_count'] += 1

    # Convert to list and sort
    result = list(months.values())
    result.sort(key=lambda x: x['month'])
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


def _restock_candidates() -> List[dict]:
    """Inventory lines below their reorder point, with the quantity and cost to refill them, most urgent first.

    Units already on order count toward the refill, so a placed order is not recommended again.
    """
    trend_by_sku = {f["item_sku"]: f["trend"] for f in demand_forecasts}
    on_order = _on_order_quantities()
    candidates = []
    for item in inventory_items:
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
def get_restock_recommendations(budget: float = Query(..., ge=0, le=MAX_RESTOCK_BUDGET)):
    """Greedy fill of the budget by priority. A line that does not fit whole gets the units the rest of the budget buys."""
    candidates = _restock_candidates()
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
    with _restock_order_lock:
        number = next(_restock_order_counter)
    order = {
        "id": f"RST-{number}", "order_number": f"RST-{now:%Y}-{number:04d}", "status": "Submitted",
        "created_date": now.isoformat(timespec="seconds"),
        "expected_delivery": (now + timedelta(days=RESTOCK_LEAD_TIME_DAYS)).isoformat(timespec="seconds"),
        "lead_time_days": RESTOCK_LEAD_TIME_DAYS, "budget": request.budget, "total_cost": total, "items": lines,
    }
    with _restock_order_lock:
        submitted_restock_orders.append(order)
    return order


@app.get("/api/restocking/orders", response_model=List[RestockOrder])
def get_restock_orders():
    """Submitted restock orders, newest first."""
    return list(reversed(submitted_restock_orders))

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
