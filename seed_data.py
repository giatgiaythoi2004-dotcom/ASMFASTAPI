# ==============================================================================
# seed_data.py - Nạp dữ liệu đơn hàng thực tế từ order_priority_dataset.csv vào DB
# Dùng được cho cả SQLite (local) và Supabase PostgreSQL (online)
# ==============================================================================

import csv  # Đọc file CSV bằng thư viện chuẩn Python (không phụ thuộc pandas)
from datetime import datetime  # Chuyển chuỗi ngày đặt hàng sang đối tượng datetime
from pathlib import Path  # Xác định đường dẫn file CSV

from sqlalchemy.orm import Session  # Phiên làm việc SQLAlchemy

from database import Base, SessionLocal, engine  # Kết nối DB hiện tại (SQLite hoặc Supabase)
import models  # Các bảng Customer, Product, Order, OrderItem

# Đường dẫn tới file CSV dữ liệu thực tế đã chuẩn hóa
BASE_DIR = Path(__file__).resolve().parent
DATASET_PATH = BASE_DIR / "data" / "order_priority_dataset.csv"
LEGACY_DATASET_PATH = BASE_DIR / "order_priority_dataset.csv"


def _parse_order_date(raw_date: str) -> datetime:
    """Chuyển đổi chuỗi ngày tháng thực tế (MM/DD/YYYY hoặc DD/MM/YYYY) sang datetime."""
    cleaned = (raw_date or "").strip()
    for fmt in ("%m/%d/%Y", "%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(cleaned, fmt)
        except ValueError:
            continue
    return datetime.now()  # Nếu không khớp định dạng thì dùng thời gian hiện tại


def seed_orders_from_csv(db: Session, limit: int = 30, reset: bool = False) -> int:
    """Nạp tối đa `limit` đơn hàng thực tế từ CSV vào database."""
    dataset_path = DATASET_PATH if DATASET_PATH.exists() else LEGACY_DATASET_PATH
    if not dataset_path.exists():
        raise FileNotFoundError(f"Không tìm thấy file dataset: {dataset_path}")

    # Nếu reset=True, xóa dữ liệu cũ để nạp lại từ đầu
    if reset:
        db.query(models.OrderItem).delete()
        db.query(models.Order).delete()
        db.query(models.Product).delete()
        db.query(models.Customer).delete()
        db.commit()

    # Các trạng thái đơn hàng thực tế để phân bổ đa dạng cho dữ liệu mẫu
    statuses = ["Pending", "Processing", "Shipped", "Completed"]
    inserted = 0

    with open(dataset_path, mode="r", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    grouped = {}
    for row in rows:
        grouped.setdefault(row["order_code"].strip(), []).append(row)

    for idx, (order_code, order_rows) in enumerate(list(grouped.items())[:limit]):
        row = order_rows[0]

        # 1. Tìm hoặc tạo mới khách hàng theo tên
        c_name = row["customer_name"].strip()
        address = f"{row.get('city', '').strip()}, {row.get('country', '').strip()}".strip(", ")
        customer = db.query(models.Customer).filter(models.Customer.name == c_name).first()
        if customer is None:
            customer = models.Customer(
                name=c_name,
                mobile=f"09{10000000 + idx:08d}"[:10],
                address=address or "Global",
            )
            db.add(customer)
            db.flush()

        # 2. Tìm hoặc tạo mới sản phẩm đầu tiên
        p_name = row["product_name"].strip()
        p_desc = row["product_description"].strip()
        unit_price = float(row["price"])
        product = db.query(models.Product).filter(models.Product.name == p_name).first()
        if product is None:
            product = models.Product(name=p_name, description=p_desc, price=unit_price)
            db.add(product)
            db.flush()

        # 3. Tạo một đơn hàng cho mỗi hóa đơn, sau đó thêm toàn bộ dòng hàng.
        total = round(sum(float(item["total"]) for item in order_rows), 2)
        order = models.Order(
            customer_id=customer.id, total=total,
            order_date=_parse_order_date(row.get("order_date", "")),
            priority=row["priority"].strip() or "Medium",
            status=statuses[idx % len(statuses)],
        )
        db.add(order)
        db.flush()
        for item in order_rows:
            item_name = item["product_name"].strip()
            item_product = db.query(models.Product).filter(models.Product.name == item_name).first()
            if item_product is None:
                item_product = models.Product(name=item_name, description=item["product_description"].strip(), price=float(item["price"]))
                db.add(item_product)
                db.flush()
            db.add(models.OrderItem(order_id=order.id, product_id=item_product.id, quantity=max(1, int(float(item["quantity"]))), price=float(item["price"])))
        inserted += 1

    db.commit()
    return inserted


if __name__ == "__main__":
    # Tạo bảng nếu chưa tồn tại (hữu ích khi lần đầu kết nối tới Supabase PostgreSQL)
    Base.metadata.create_all(bind=engine)
    session = SessionLocal()
    try:
        count = seed_orders_from_csv(session, limit=30, reset=True)
        print(f"Đã nạp thành công {count} đơn hàng thực tế vào database!")
    finally:
        session.close()
