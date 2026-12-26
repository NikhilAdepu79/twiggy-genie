
import os

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from main import (
    user_ctx,
    user_from_token,
    search_restaurants_impl,
    menu_impl,
    add_impl,
    cart_impl,
    preview_impl,
    place_impl,
    conn,
    init_db,
)

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from pydantic import BaseModel


# --------------------------------------------------
# DATABASE INITIALIZATION
# --------------------------------------------------

init_db()


# --------------------------------------------------
# OUTPUT SCHEMAS
# --------------------------------------------------

class RestaurantHit(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    eta_minutes: int
    travel_minutes: int
    price_from: int
    eligible_dishes: int


class DishOutput(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float


class RestaurantSummary(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    is_open: bool


class MenuOutput(BaseModel):
    restaurant: RestaurantSummary
    dishes: list[DishOutput]


class CartLine(BaseModel):
    dish_id: str
    dish: str
    restaurant_id: str
    restaurant: str
    quantity: int
    unit_price: int
    line_total: int


class CartOutput(BaseModel):
    items: list[CartLine]
    total: int
    currency: str
    item_count: int
    requires_extra_approval: bool | None = None
    message: str | None = None


class PreviewOutput(BaseModel):
    confirmation_id: str | None = None
    expires_in_seconds: int | None = None
    cart: CartOutput
    requires_user_confirmation: bool | None = None
    requires_extra_approval: bool | None = None
    approved_over_2000: bool | None = None
    message: str | None = None


class OrderOutput(BaseModel):
    order_id: str
    status: str
    total: int
    message: str | None = None


# --------------------------------------------------
# MCP TRANSPORT SECURITY
# --------------------------------------------------

allowed_hosts = [
    host.strip()
    for host in os.getenv(
        "MCP_ALLOWED_HOSTS",
        "localhost:*,127.0.0.1:*"
    ).split(",")
    if host.strip()
]

transport_security = TransportSecuritySettings(
    allowed_hosts=allowed_hosts,
    allowed_origins=[]
)


# --------------------------------------------------
# FASTMCP SERVER
# --------------------------------------------------

mcp = FastMCP(
    "Twiggy Genie",
    json_response=True,
    transport_security=transport_security
)


# --------------------------------------------------
# MCP TOOL 1: SEARCH RESTAURANTS
# --------------------------------------------------

@mcp.tool()
def search_restaurants(
    city: str | None = None,
    cuisine: str | None = None,
    veg_only: bool = False,
    max_price: int | None = None,
    min_rating: float | None = None,
    max_eta: int | None = None,
    query: str | None = None
) -> list[RestaurantHit]:
    """Search open restaurants using location, cuisine, price, rating and ETA filters."""

    results = search_restaurants_impl(
        city,
        cuisine,
        veg_only,
        max_price,
        min_rating,
        max_eta,
        query
    )

    return [
        RestaurantHit.model_validate(item)
        for item in results
    ]


# --------------------------------------------------
# MCP TOOL 2: GET MENU
# --------------------------------------------------

@mcp.tool()
def get_menu(restaurant_id: str) -> dict:
    """Get a restaurant menu filtered by user dietary and allergen restrictions."""

    return menu_impl(restaurant_id)


# --------------------------------------------------
# MCP TOOL 3: ADD TO CART
# --------------------------------------------------

@mcp.tool()
def add_to_cart(
    dish_id: str,
    quantity: int = 1
) -> CartOutput:
    """Add a dish after server-side dietary, allergen and restaurant availability checks."""

    result = add_impl(dish_id, quantity)

    return CartOutput.model_validate(result)


# --------------------------------------------------
# MCP TOOL 4: VIEW CART
# --------------------------------------------------

@mcp.tool()
def view_cart() -> CartOutput:
    """View the authenticated user's current shopping cart."""

    return CartOutput.model_validate(cart_impl())


# --------------------------------------------------
# MCP TOOL 5: PREVIEW ORDER
# --------------------------------------------------

@mcp.tool()
def preview_order(
    approve_over_2000: bool = False
) -> PreviewOutput:
    """
    Preview the cart and generate a one-time confirmation ID.

    Orders above ₹2,000 require explicit additional user approval.
    The confirmation ID must be used to place the order.
    """

    result = preview_impl(approve_over_2000)

    return PreviewOutput.model_validate(result)


# --------------------------------------------------
# MCP TOOL 6: PLACE ORDER
# --------------------------------------------------

@mcp.tool()
def place_order(
    confirmation_id: str
) -> OrderOutput:
    """
    Place an order only with a valid, unexpired,
    unused confirmation ID from preview_order.
    """

    result = place_impl(confirmation_id)

    return OrderOutput.model_validate(result)


# --------------------------------------------------
# MCP TOOL 7: TRACK ORDER
# --------------------------------------------------

@mcp.tool()
def track_order(order_id: str) -> OrderOutput:
    """Track an order belonging to the authenticated user."""

    from main import current_user

    user = current_user()

    database = conn()

    row = database.execute(
        """
        SELECT *
        FROM orders
        WHERE id = ? AND user_id = ?
        """,
        (order_id, user["id"])
    ).fetchone()

    database.close()

    if not row:
        raise ValueError("Order not found")

    return OrderOutput(
        order_id=order_id,
        status=row["status"],
        total=row["total"]
    )


# --------------------------------------------------
# MCP TOOL 8: CANCEL ORDER
# --------------------------------------------------

@mcp.tool()
def cancel_order(order_id: str) -> OrderOutput:
    """Cancel an order only while its status is PLACED or ACCEPTED."""

    from main import current_user

    user = current_user()

    database = conn()

    row = database.execute(
        """
        SELECT status, total
        FROM orders
        WHERE id = ? AND user_id = ?
        """,
        (order_id, user["id"])
    ).fetchone()

    if not row:
        database.close()
        raise ValueError("Order not found")

    if row["status"] not in ("PLACED", "ACCEPTED"):
        database.close()
        raise ValueError("Order can no longer be cancelled")

    database.execute(
        """
        UPDATE orders
        SET status = 'CANCELLED'
        WHERE id = ?
        """,
        (order_id,)
    )

    database.commit()
    database.close()

    return OrderOutput(
        order_id=order_id,
        status="CANCELLED",
        total=row["total"]
    )


# --------------------------------------------------
# AUTHENTICATION MIDDLEWARE
# --------------------------------------------------

class AuthMiddleware(BaseHTTPMiddleware):

    async def dispatch(self, request, call_next):

        if request.url.path.rstrip("/") != "/mcp":
            return await call_next(request)

        auth_header = request.headers.get(
            "authorization",
            ""
        )

        if not auth_header.startswith("Bearer "):
            return JSONResponse(
                {"error": "Valid bearer token required"},
                status_code=401
            )

        try:
            token_value = auth_header.removeprefix(
                "Bearer "
            ).strip()

            user = user_from_token(token_value)

            if not user:
                raise ValueError("Invalid token")

        except Exception:
            return JSONResponse(
                {"error": "Valid bearer token required"},
                status_code=401
            )

        context_token = user_ctx.set(user["id"])

        try:
            response = await call_next(request)
            return response

        finally:
            user_ctx.reset(context_token)


# --------------------------------------------------
# ASGI APPLICATION
# --------------------------------------------------

# Transport security is already configured in FastMCP.
# Do not pass transport_security again here.

app = mcp.streamable_http_app()

app.add_middleware(AuthMiddleware)


# --------------------------------------------------
# START SERVER
# --------------------------------------------------

if __name__ == "__main__":

    import uvicorn

    uvicorn.run(
        app,
        host="127.0.0.1",
        port=int(os.getenv("MCP_PORT", "8001")),
        proxy_headers=True,
        forwarded_allow_ips="127.0.0.1"
    )
