# ==============================================================================
# main.py - Ứng dụng FastAPI quản lý đơn hàng và AI Priority
# Hỗ trợ chạy local (SQLite) và deploy online (Vercel + Supabase PostgreSQL)
# ==============================================================================

from datetime import datetime  # Xử lý ngày giờ đặt hàng
import logging  # Ghi log hoạt động hệ thống (tiêu chí Y4)
import os  # Đọc biến môi trường API_KEY
from pathlib import Path  # Xác định đường dẫn tuyệt đối cho thư mục templates (chuẩn Vercel)

from fastapi import (  # Các thành phần cốt lõi của FastAPI
    Depends,
    FastAPI,
    Form,
    HTTPException,
    Query,
    Request,
    Security,
)
from fastapi.responses import HTMLResponse, RedirectResponse  # Trả về HTML hoặc chuyển hướng trang
from fastapi.security import APIKeyHeader  # Xác thực API Key qua header X-API-Key (tiêu chí Y4)
from fastapi.templating import Jinja2Templates  # Render giao diện HTML bằng Jinja2
from sqlalchemy import text  # Chạy câu lệnh SQL kiểm tra kết nối DB ở /health
from sqlalchemy.orm import Session  # Quản lý phiên làm việc với database

from database import Base, DATABASE_URL, SessionLocal, engine  # Cấu hình DB (SQLite hoặc Supabase)
import models  # Các bảng ORM: Customer, Product, Order, OrderItem, OrderLog
from priority_classifier import (  # Module 2: Mô hình Logistic Regression (.pkl)
    is_model_loaded,
    predict_order_priority,
    predict_order_priority_with_confidence,
)
import schemas  # Các Pydantic schema kiểm tra dữ liệu vào/ra
from seed_data import seed_orders_from_csv  # Hàm nạp dữ liệu thực tế từ Global Superstore CSV

# Cấu hình logging hệ thống chuẩn để theo dõi hoạt động và lỗi trên Vercel/Local
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("order_ai")

# Tạo bảng tự động cho local và lần chạy đầu tiên trên Supabase.
# Có thêm supabase_schema.sql để có thể khởi tạo chủ động trong SQL Editor.
try:
    Base.metadata.create_all(bind=engine)
except Exception:
    # Không làm hỏng việc import ASGI app; /health sẽ báo lỗi cấu hình/kết nối cụ thể.
    logger.exception("Không thể khởi tạo schema database khi import ứng dụng")

# Khởi tạo ứng dụng FastAPI
app = FastAPI(title="Quản lý đơn hàng và AI ưu tiên")

# Dùng đường dẫn tuyệt đối tới thư mục templates để chạy ổn định trên Vercel serverless
TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

# Khai báo cơ chế bảo mật bằng API Key trong header "X-API-Key"
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def verify_api_key(api_key: str | None = Security(api_key_header)) -> str:
    """Xác thực API Key cho các endpoint JSON nếu biến môi trường API_KEY được bật."""
    expected_key = os.getenv("API_KEY", "").strip()
    if not expected_key:
        # Nếu chưa cấu hình API_KEY (môi trường dev local), cho phép truy cập để tiện test
        return "dev-mode"
    if api_key != expected_key:
        logger.warning("Từ chối truy cập API do sai hoặc thiếu X-API-Key")
        raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key")
    return api_key


def get_db():
    """Dependency cung cấp DB session cho mỗi request và tự đóng khi xong."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def resolve_priority(priority: str | None, description: str) -> schemas.PriorityLevel:
    """Giữ nhãn chọn tay (High/Medium/Low) hoặc tự động dự đoán bằng AI khi là Auto."""
    cleaned = (priority or "").strip()
    if cleaned in ("High", "Medium", "Low"):  # Nếu người dùng đã chọn tay nhãn hợp lệ
        return cleaned
    return predict_order_priority(description)  # Ngược lại gọi mô hình AI dự đoán


def build_priority_features(
    product_description: str,
    product_name: str = "",
    category: str = "",
    sub_category: str = "",
    ship_mode: str = "",
    segment: str = "",
    shipping_cost: float | None = None,
    quantity: int = 1,
    unit_price: float = 0.0,
    order_total: float | None = None,
    country: str = "",
) -> str:
    """Tạo input cùng format với dữ liệu thực tế dùng để train model."""
    parts = [product_name.strip(), product_description.strip()]
    if category.strip():
        parts.append(f"Category: {category.strip()}")
    if sub_category.strip():
        parts.append(f"Sub-Category: {sub_category.strip()}")
    if ship_mode.strip():
        parts.append(f"Ship Mode: {ship_mode.strip()}")
    if segment.strip():
        parts.append(f"Segment: {segment.strip()}")
    if shipping_cost is not None:
        parts.append(f"Shipping Cost: {shipping_cost:.2f}")
    if country.strip():
        parts.append(f"Country: {country.strip()}")
    parts.append(f"Quantity: {max(1, quantity)}")
    size_band = "Bulk" if quantity >= 10 else "Standard" if quantity >= 3 else "Small"
    parts.append(f"Order Size: {size_band}")
    parts.append(f"Unit Price: {max(0.0, unit_price):.2f}")
    computed_total = order_total if order_total is not None else max(0, quantity) * max(0.0, unit_price)
    parts.append(f"Order Total: {max(0.0, computed_total):.2f}")
    return " | ".join(part for part in parts if part)


def _get_or_create_customer(
    db: Session,
    customer_id: int | None,
    name: str,
    mobile: str,
    address: str,
) -> models.Customer:
    """Tìm khách hàng theo ID hoặc tên; nếu chưa có thì tạo mới trong DB."""
    if customer_id is not None:
        customer = db.query(models.Customer).filter(models.Customer.id == customer_id).first()
        if customer:
            customer.name = name.strip()
            customer.mobile = mobile.strip() or customer.mobile
            customer.address = address.strip() or customer.address
            return customer

    customer = db.query(models.Customer).filter(models.Customer.name == name.strip()).first()
    if customer:
        if mobile.strip():
            customer.mobile = mobile.strip()
        if address.strip():
            customer.address = address.strip()
        return customer

    customer = models.Customer(
        name=name.strip(),
        mobile=mobile.strip() or "0000000000",
        address=address.strip() or "Chưa cập nhật",
    )
    db.add(customer)
    db.flush()  # Đẩy xuống DB để lấy customer.id ngay trong transaction
    return customer


def _get_or_create_product(
    db: Session,
    product_id: int | None,
    name: str,
    description: str,
    price: float,
) -> models.Product:
    """Tìm sản phẩm theo ID hoặc tên; nếu chưa có thì tạo mới trong DB."""
    if product_id is not None:
        product = db.query(models.Product).filter(models.Product.id == product_id).first()
        if product:
            product.name = name.strip()
            if description.strip():
                product.description = description.strip()
            product.price = price
            return product

    product = db.query(models.Product).filter(models.Product.name == name.strip()).first()
    if product:
        if description.strip():
            product.description = description.strip()
        product.price = price
        return product

    product = models.Product(
        name=name.strip(),
        description=description.strip(),
        price=price,
    )
    db.add(product)
    db.flush()  # Đẩy xuống DB để lấy product.id ngay trong transaction
    return product


def serialize_order(order: models.Order) -> dict:
    """Chuyển đổi ORM Order (kèm Customer và OrderItems) thành dict chuẩn để trả API/UI."""
    customer = order.customer
    items_out = []
    product_names = []
    descriptions = []

    for item in order.items:
        prod = item.product
        p_name = prod.name if prod else f"Product #{item.product_id}"
        p_desc = prod.description if prod else ""
        product_names.append(f"{p_name} (x{item.quantity})" if item.quantity > 1 else p_name)
        if p_desc:
            descriptions.append(p_desc)
        items_out.append(
            {
                "id": item.id,
                "order_id": item.order_id,
                "product_id": item.product_id,
                "product_name": p_name,
                "product_description": p_desc,
                "quantity": item.quantity,
                "price": item.price,
            }
        )

    return {
        "order_id": order.id,
        "customer_id": order.customer_id,
        "customer_name": customer.name if customer else "",
        "customer_mobile": customer.mobile if customer else "",
        "customer_address": customer.address if customer else "",
        "total": round(float(order.total), 2),
        "product": ", ".join(product_names),
        "order_date": order.order_date,
        "product_description": " | ".join(dict.fromkeys(descriptions)),
        "priority": order.priority,
        "status": order.status,
        "items": items_out,
    }


def _filter_serialized_orders(
    rows: list[dict],
    priority: str = "",
    status: str = "",
    q: str = "",
) -> list[dict]:
    """Lọc danh sách đơn hàng theo priority, status hoặc từ khóa tìm kiếm."""
    p_filter = priority.strip().lower()
    s_filter = status.strip().lower()
    q_filter = q.strip().lower()

    filtered = []
    for row in rows:
        if p_filter and row["priority"].lower() != p_filter:
            continue
        if s_filter and row["status"].lower() != s_filter:
            continue
        if q_filter:
            searchable = f"{row['customer_name']} {row['product']} {row['product_description']}".lower()
            if q_filter not in searchable:
                continue
        filtered.append(row)
    return filtered


def _compute_stats(rows: list[dict]) -> dict:
    """Tính thống kê nhanh: tổng đơn, tổng doanh thu, số lượng theo priority và status."""
    by_priority = {"High": 0, "Medium": 0, "Low": 0}
    by_status: dict[str, int] = {}
    total_revenue = 0.0

    for row in rows:
        p = row["priority"]
        by_priority[p] = by_priority.get(p, 0) + 1
        st = row["status"]
        by_status[st] = by_status.get(st, 0) + 1
        total_revenue += float(row["total"])

    return {
        "total_orders": len(rows),
        "total_revenue": round(total_revenue, 2),
        "by_priority": by_priority,
        "by_status": by_status,
    }


# ==================== TRANG CHỦ & KIỂM TRA HỆ THỐNG ====================

@app.get("/", include_in_schema=False)
def root_redirect():
    """Chuyển hướng từ đường dẫn gốc '/' sang giao diện quản lý '/orders/ui'."""
    return RedirectResponse(url="/orders/ui", status_code=302)


@app.get("/health")
def health_check(db: Session = Depends(get_db)):
    """Kiểm tra trạng thái kết nối database (SQLite/Supabase) và mô hình AI."""
    db_backend = "sqlite" if DATABASE_URL.startswith("sqlite") else "postgresql (supabase)"
    try:
        db.execute(text("SELECT 1"))  # Thử truy vấn nhẹ để xác nhận DB đang hoạt động
    except Exception as exc:
        logger.exception("Health check database thất bại")
        raise HTTPException(status_code=503, detail=f"Database unavailable: {exc}") from exc
    return {
        "status": "ok",
        "database": db_backend,
        "ml_model_loaded": is_model_loaded(),
        "api_key_protection": bool(os.getenv("API_KEY", "").strip()),
    }


@app.get("/stats", dependencies=[Depends(verify_api_key)])
def get_order_stats(db: Session = Depends(get_db)):
    """Trả về thống kê tổng quan đơn hàng theo priority và status."""
    orders = db.query(models.Order).all()
    rows = [serialize_order(o) for o in orders]
    return _compute_stats(rows)


@app.post("/seed", dependencies=[Depends(verify_api_key)])
def seed_real_orders(
    limit: int = Query(30, ge=1, le=200),
    reset: bool = Query(False),
    db: Session = Depends(get_db),
):
    """Nạp dữ liệu giao dịch thật UCI đã làm sạch vào DB."""
    existing = db.query(models.Order).count()
    if existing > 0 and not reset:
        return {
            "message": f"Database đã có {existing} đơn hàng. Truyền reset=true nếu muốn nạp lại.",
            "inserted": 0,
        }
    inserted = seed_orders_from_csv(db, limit=limit, reset=reset)
    logger.info("Đã nạp %s đơn hàng thực tế vào database", inserted)
    return {"message": f"Đã nạp {inserted} đơn hàng thực tế vào database.", "inserted": inserted}


# ==================== GIAO DIỆN JINJA2 (NHẬP - LỌC - THÊM - SỬA - XÓA) ====================

@app.get("/orders/ui", response_class=HTMLResponse)
def orders_ui(
    request: Request,
    priority: str = Query(""),
    status: str = Query(""),
    q: str = Query(""),
    db: Session = Depends(get_db),
):
    """Hiển thị trang quản lý đơn hàng kèm thống kê, bộ lọc và bảng OrderLogs."""
    orders = db.query(models.Order).order_by(models.Order.id.desc()).all()
    all_rows = [serialize_order(o) for o in orders]
    stats = _compute_stats(all_rows)
    filtered_rows = _filter_serialized_orders(all_rows, priority=priority, status=status, q=q)
    order_logs = db.query(models.OrderLog).order_by(models.OrderLog.id.desc()).limit(20).all()

    return templates.TemplateResponse(
        request=request,
        name="orders.html",
        context={
            "orders": filtered_rows,
            "stats": stats,
            "order_logs": order_logs,
            "filter_priority": priority,
            "filter_status": status,
            "filter_q": q,
        },
    )


@app.post("/orders/ui")
def create_order_ui(
    customer_name: str = Form(...),
    customer_mobile: str = Form("0000000000"),
    customer_address: str = Form("Chưa cập nhật"),
    product: str = Form(...),
    product_description: str = Form(""),
    category: str = Form(""),
    sub_category: str = Form(""),
    ship_mode: str = Form(""),
    segment: str = Form(""),
    shipping_cost: float = Form(0.0),
    quantity: int = Form(1),
    price: float = Form(0.0),
    order_date: str = Form(""),
    priority: str = Form("Auto"),
    status: str = Form("Pending"),
    db: Session = Depends(get_db),
):
    """Xử lý form thêm đơn hàng mới."""
    parsed_date = datetime.now()
    if order_date.strip():
        try:
            parsed_date = datetime.fromisoformat(order_date.strip())
        except ValueError:
            parsed_date = datetime.now()

    # Nếu priority là "Auto" thì AI tự phân loại từ tên + mô tả sản phẩm
    resolved_priority = resolve_priority(
        priority,
        build_priority_features(
            product_description,
            product_name=product,
            category=category,
            sub_category=sub_category,
            ship_mode=ship_mode,
            segment=segment,
            shipping_cost=shipping_cost,
            quantity=quantity,
            unit_price=price,
            order_total=quantity * price,
        ),
    )

    customer = _get_or_create_customer(
        db=db,
        customer_id=None,
        name=customer_name,
        mobile=customer_mobile,
        address=customer_address,
    )
    prod = _get_or_create_product(
        db=db,
        product_id=None,
        name=product,
        description=product_description,
        price=price,
    )

    qty = max(1, quantity)
    order = models.Order(
        customer_id=customer.id,
        total=qty * price,
        order_date=parsed_date,
        priority=resolved_priority,
        status=status.strip() or "Pending",
    )
    db.add(order)
    db.flush()

    db.add(
        models.OrderItem(
            order_id=order.id,
            product_id=prod.id,
            quantity=qty,
            price=price,
        )
    )
    db.commit()
    logger.info("UI tạo đơn #%s (priority=%s)", order.id, resolved_priority)

    return RedirectResponse(url="/orders/ui", status_code=303)


@app.get("/orders/ui/{order_id}/edit", response_class=HTMLResponse)
def edit_order_ui(order_id: int, request: Request, db: Session = Depends(get_db)):
    """Hiển thị trang chỉnh sửa thông tin một đơn hàng theo order_id."""
    order = db.query(models.Order).filter(models.Order.id == order_id).first()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")

    data = serialize_order(order)
    first_item = order.items[0] if order.items else None
    data["quantity"] = first_item.quantity if first_item else 1
    data["unit_price"] = first_item.price if first_item else data["total"]
    data["order_date_input"] = order.order_date.strftime("%Y-%m-%dT%H:%M")

    return templates.TemplateResponse(
        request=request,
        name="order_edit.html",
        context={"order": data},
    )


@app.post("/orders/ui/{order_id}/edit")
def update_order_ui(
    order_id: int,
    customer_name: str = Form(...),
    customer_mobile: str = Form("0000000000"),
    customer_address: str = Form("Chưa cập nhật"),
    product: str = Form(...),
    product_description: str = Form(""),
    quantity: int = Form(1),
    unit_price: float = Form(0.0),
    order_date: str = Form(""),
    priority: schemas.PriorityLevel = Form("Medium"),
    status: str = Form("Pending"),
    db: Session = Depends(get_db),
):
    """Lưu cập nhật đơn hàng sau khi chỉnh sửa trên giao diện Web."""
    order = db.query(models.Order).filter(models.Order.id == order_id).first()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")

    customer = _get_or_create_customer(
        db=db,
        customer_id=order.customer_id,
        name=customer_name,
        mobile=customer_mobile,
        address=customer_address,
    )

    first_item = order.items[0] if order.items else None
    prod = _get_or_create_product(
        db=db,
        product_id=first_item.product_id if first_item else None,
        name=product,
        description=product_description,
        price=unit_price,
    )

    for old_item in list(order.items):
        db.delete(old_item)

    qty = max(1, quantity)
    db.add(
        models.OrderItem(
            order_id=order.id,
            product_id=prod.id,
            quantity=qty,
            price=unit_price,
        )
    )

    order.customer_id = customer.id
    order.total = qty * unit_price
    if order_date.strip():
        try:
            order.order_date = datetime.fromisoformat(order_date.strip())
        except ValueError:
            pass
    order.priority = priority
    order.status = status.strip() or "Pending"

    db.commit()
    logger.info("UI cập nhật đơn #%s", order.id)
    return RedirectResponse(url="/orders/ui", status_code=303)


@app.post("/orders/ui/{order_id}/delete")
def delete_order_ui(order_id: int, db: Session = Depends(get_db)):
    """Xóa đơn hàng từ giao diện Web và quay lại danh sách."""
    order = db.query(models.Order).filter(models.Order.id == order_id).first()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")

    db.delete(order)
    db.commit()
    logger.info("UI xóa đơn #%s", order_id)
    return RedirectResponse(url="/orders/ui", status_code=303)


# ==================== API DỰ ĐOÁN PRIORITY & LỊCH SỬ EMAIL (MODULE 2 & 3) ====================

@app.post(
    "/predict-priority",
    response_model=schemas.PriorityPredictResponse,
    dependencies=[Depends(verify_api_key)],
)
def predict_priority_endpoint(payload: schemas.PriorityPredictRequest):
    """API dự đoán nhãn priority (High/Medium/Low) và xác suất từ product_description."""
    feature_text = build_priority_features(
        payload.product_description,
        product_name=payload.product_name,
        category=payload.category,
        sub_category=payload.sub_category,
        ship_mode=payload.ship_mode,
        segment=payload.segment,
        shipping_cost=payload.shipping_cost,
        quantity=payload.quantity,
        unit_price=payload.unit_price,
        order_total=payload.order_total,
        country=payload.country,
    )
    predicted, confidence = predict_order_priority_with_confidence(feature_text)
    return {
        "product_description": payload.product_description,
        "predicted_priority": predicted,
        "confidence": confidence,
    }


@app.post(
    "/predict-priority/ui",
    response_model=schemas.PriorityPredictResponse,
)
def predict_priority_ui_endpoint(payload: schemas.PriorityPredictRequest):
    """Dự đoán cho giao diện HTML; không lộ API key ở phía trình duyệt."""
    feature_text = build_priority_features(
        payload.product_description,
        product_name=payload.product_name,
        category=payload.category,
        sub_category=payload.sub_category,
        ship_mode=payload.ship_mode,
        segment=payload.segment,
        shipping_cost=payload.shipping_cost,
        quantity=payload.quantity,
        unit_price=payload.unit_price,
        order_total=payload.order_total,
        country=payload.country,
    )
    predicted, confidence = predict_order_priority_with_confidence(feature_text)
    return {
        "product_description": payload.product_description,
        "predicted_priority": predicted,
        "confidence": confidence,
    }


@app.get(
    "/order-logs",
    response_model=list[schemas.OrderLogOut],
    dependencies=[Depends(verify_api_key)],
)
def list_order_logs(db: Session = Depends(get_db)):
    """Lấy danh sách các email phản hồi AI đã soạn và lưu trong bảng OrderLogs."""
    return db.query(models.OrderLog).order_by(models.OrderLog.id.desc()).all()


# ==================== API JSON CRUD ====================

@app.post(
    "/orders",
    response_model=schemas.OrderOut,
    status_code=201,
    dependencies=[Depends(verify_api_key)],
)
def create_order(
    payload: schemas.OrderCreate,
    db: Session = Depends(get_db),
):
    """Tạo đơn hàng mới qua API JSON và tự động phân loại priority."""
    customer = _get_or_create_customer(
        db=db,
        customer_id=payload.customer_id,
        name=payload.customer_name,
        mobile=payload.customer_mobile,
        address=payload.customer_address,
    )

    # Ghép tên sản phẩm và mô tả từ tất cả items để mô hình AI có đủ ngữ cảnh dự đoán
    combined_desc = " ".join(
        build_priority_features(
            item.product_description,
            product_name=item.product_name,
            category=item.category,
            sub_category=item.sub_category,
            ship_mode=item.ship_mode,
            segment=item.segment,
            shipping_cost=item.shipping_cost,
            quantity=item.quantity,
            unit_price=item.price,
            order_total=item.quantity * item.price,
        )
        for item in payload.items
    )
    resolved_priority = resolve_priority(payload.priority, combined_desc)

    order = models.Order(
        customer_id=customer.id,
        total=0.0,
        order_date=payload.order_date or datetime.now(),
        priority=resolved_priority,
        status=payload.status.strip() or "Pending",
    )
    db.add(order)
    db.flush()

    calculated_total = 0.0
    for item_in in payload.items:
        product = _get_or_create_product(
            db=db,
            product_id=item_in.product_id,
            name=item_in.product_name,
            description=item_in.product_description,
            price=item_in.price,
        )
        line_total = item_in.quantity * item_in.price
        calculated_total += line_total
        db.add(
            models.OrderItem(
                order_id=order.id,
                product_id=product.id,
                quantity=item_in.quantity,
                price=item_in.price,
            )
        )

    order.total = calculated_total
    db.commit()
    db.refresh(order)
    logger.info("API tạo đơn #%s (priority=%s)", order.id, resolved_priority)

    return serialize_order(order)


@app.get(
    "/orders",
    response_model=list[schemas.OrderOut],
    dependencies=[Depends(verify_api_key)],
)
def list_orders(
    priority: str = Query(""),
    status: str = Query(""),
    q: str = Query(""),
    db: Session = Depends(get_db),
):
    """Lấy danh sách đơn hàng (hỗ trợ lọc theo priority, status và tìm kiếm từ khóa q)."""
    orders = db.query(models.Order).order_by(models.Order.id.desc()).all()
    rows = [serialize_order(o) for o in orders]
    return _filter_serialized_orders(rows, priority=priority, status=status, q=q)


@app.get(
    "/orders/{order_id}",
    response_model=schemas.OrderOut,
    dependencies=[Depends(verify_api_key)],
)
def get_order_detail(order_id: int, db: Session = Depends(get_db)):
    """Lấy chi tiết 1 đơn hàng theo order_id."""
    order = db.query(models.Order).filter(models.Order.id == order_id).first()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    return serialize_order(order)


@app.put(
    "/orders/{order_id}",
    response_model=schemas.OrderOut,
    dependencies=[Depends(verify_api_key)],
)
def update_order(order_id: int, payload: schemas.OrderUpdate, db: Session = Depends(get_db)):
    """Cập nhật toàn bộ thông tin đơn hàng theo order_id."""
    order = db.query(models.Order).filter(models.Order.id == order_id).first()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")

    customer = _get_or_create_customer(
        db=db,
        customer_id=order.customer_id,
        name=payload.customer_name,
        mobile=payload.customer_mobile,
        address=payload.customer_address,
    )

    first_item = order.items[0] if order.items else None
    current_price = first_item.price if first_item else 0.0
    unit_price = payload.unit_price if payload.unit_price is not None else (
        (payload.total / payload.quantity) if payload.total is not None and payload.quantity > 0 else current_price
    )

    product = _get_or_create_product(
        db=db,
        product_id=first_item.product_id if first_item else None,
        name=payload.product,
        description=payload.product_description,
        price=unit_price,
    )

    # Xóa item cũ và ghi lại item mới khi cập nhật qua PUT
    for old_item in list(order.items):
        db.delete(old_item)

    new_total = payload.total if payload.total is not None else (payload.quantity * unit_price)
    db.add(
        models.OrderItem(
            order_id=order.id,
            product_id=product.id,
            quantity=payload.quantity,
            price=unit_price,
        )
    )

    order.customer_id = customer.id
    order.total = new_total
    if payload.order_date is not None:
        order.order_date = payload.order_date
    order.priority = payload.priority
    order.status = payload.status.strip() or order.status

    db.commit()
    db.refresh(order)
    logger.info("API cập nhật đơn #%s", order.id)
    return serialize_order(order)


@app.delete("/orders/{order_id}", dependencies=[Depends(verify_api_key)])
def delete_order(order_id: int, db: Session = Depends(get_db)):
    """Xóa đơn hàng theo order_id."""
    order = db.query(models.Order).filter(models.Order.id == order_id).first()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")

    db.delete(order)
    db.commit()
    logger.info("API xóa đơn #%s", order_id)
    return {"message": f"Order {order_id} deleted"}
