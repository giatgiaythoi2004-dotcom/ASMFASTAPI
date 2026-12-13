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
DATASET_PATH = Path(__file__).resolve().parent / "order_priority_dataset.csv"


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
    if not DATASET_PATH.exists():
        raise FileNotFoundError(f"Không tìm thấy file dataset: {DATASET_PATH}")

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

    with open(DATASET_PATH, mode="r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for idx, row in enumerate(reader):
            if idx >= limit:
                break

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

            # 2. Tìm hoặc tạo mới sản phẩm
            p_name = row["product_name"].strip()
            p_desc = row["product_description"].strip()
            unit_price = float(row["price"])
            product = db.query(models.Product).filter(models.Product.name == p_name).first()
            if product is None:
                product = models.Product(
                    name=p_name,
                    description=p_desc,
                    price=unit_price,
                )
                db.add(product)
                db.flush()

            # 3. Tạo đơn hàng và dòng chi tiết đơn hàng
            qty = max(1, int(float(row["quantity"])))
            total = round(float(row["total"]), 2)
            order = models.Order(
                customer_id=customer.id,
                total=total,
                order_date=_parse_order_date(row.get("order_date", "")),
                priority=row["priority"].strip() or "Medium",
                status=statuses[idx % len(statuses)],
            )
            db.add(order)
            db.flush()

            db.add(
                models.OrderItem(
                    order_id=order.id,
                    product_id=product.id,
                    quantity=qty,
                    price=unit_price,
                )
            )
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
