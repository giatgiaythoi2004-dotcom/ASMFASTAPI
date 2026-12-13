# ==============================================================================
# models.py - Định nghĩa các bảng cơ sở dữ liệu bằng SQLAlchemy ORM
# Tương thích cả SQLite (local) và Supabase PostgreSQL (online)
# ==============================================================================

from datetime import datetime  # Lưu thời gian đặt hàng mặc định

from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, String, Text  # Các kiểu dữ liệu cột SQL
from sqlalchemy.orm import relationship  # Thiết lập quan hệ khóa ngoại giữa các bảng

from database import Base  # Lớp Base dùng để đăng ký model với SQLAlchemy


class Customer(Base):
    """Bảng customers: Lưu thông tin khách hàng."""
    __tablename__ = "customers"

    id = Column(Integer, primary_key=True, index=True)  # Khóa chính tự tăng
    name = Column(String, nullable=False)  # Tên khách hàng (bắt buộc)
    mobile = Column(String, nullable=False)  # Số điện thoại liên hệ
    address = Column(String, nullable=False)  # Địa chỉ giao hàng (hoặc Thành phố/Quốc gia)

    # Quan hệ 1-nhiều: 1 khách hàng có thể có nhiều đơn hàng; xóa khách sẽ xóa các đơn liên quan
    orders = relationship("Order", back_populates="customer", cascade="all, delete-orphan")


class Product(Base):
    """Bảng products: Lưu thông tin sản phẩm."""
    __tablename__ = "products"

    id = Column(Integer, primary_key=True, index=True)  # Khóa chính tự tăng
    name = Column(String, nullable=False)  # Tên sản phẩm
    description = Column(String, nullable=False, default="")  # Mô tả sản phẩm (dùng cho AI phân loại)
    price = Column(Float, nullable=False)  # Đơn giá sản phẩm

    # Quan hệ 1-nhiều: 1 sản phẩm có thể nằm trong nhiều dòng chi tiết đơn hàng
    order_items = relationship("OrderItem", back_populates="product")


class Order(Base):
    """Bảng orders: Lưu thông tin đơn hàng chính."""
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True, index=True)  # Mã đơn hàng (order_id)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)  # Khóa ngoại trỏ tới customers.id
    total = Column(Float, nullable=False, default=0.0)  # Tổng giá trị đơn hàng
    order_date = Column(DateTime, nullable=False, default=datetime.now)  # Ngày giờ đặt hàng
    status = Column(String, nullable=False, default="Pending")  # Trạng thái đơn (Pending/Processing/Shipped/Completed)
    priority = Column(String, nullable=False, default="Medium")  # Mức ưu tiên (High / Medium / Low)

    # Quan hệ ngược tới khách hàng sở hữu đơn
    customer = relationship("Customer", back_populates="orders")
    # Quan hệ 1-nhiều tới danh sách sản phẩm trong đơn (order_items)
    items = relationship("OrderItem", back_populates="order", cascade="all, delete-orphan")
    # Quan hệ 1-nhiều tới bảng lịch sử soạn email AI (order_logs)
    logs = relationship("OrderLog", back_populates="order", cascade="all, delete-orphan")


class OrderItem(Base):
    """Bảng order_items: Lưu chi tiết từng sản phẩm và số lượng trong mỗi đơn hàng."""
    __tablename__ = "order_items"

    id = Column(Integer, primary_key=True, index=True)  # Khóa chính dòng chi tiết
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False)  # Khóa ngoại trỏ tới orders.id
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)  # Khóa ngoại trỏ tới products.id
    quantity = Column(Integer, nullable=False, default=1)  # Số lượng mua
    price = Column(Float, nullable=False)  # Đơn giá tại thời điểm đặt hàng

    # Quan hệ ngược tới đơn hàng và sản phẩm
    order = relationship("Order", back_populates="items")
    product = relationship("Product", back_populates="order_items")


class OrderLog(Base):
    """Bảng order_logs (OrderLogs): Lưu kết quả soạn email tự động cho đơn priority High."""
    __tablename__ = "order_logs"

    id = Column(Integer, primary_key=True, index=True)  # Khóa chính bản ghi log
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False)  # Khóa ngoại trỏ tới orders.id
    customer_name = Column(String, nullable=False)  # Tên khách hàng nhận email
    priority = Column(String, nullable=False)  # Mức ưu tiên tại thời điểm gửi (High)
    email_subject = Column(String, nullable=False)  # Tiêu đề email AI đã soạn
    email_body = Column(Text, nullable=False)  # Nội dung email AI đã soạn
    ai_provider = Column(String, nullable=False, default="openai")  # Nguồn tạo: openai hoặc fallback-template
    created_at = Column(DateTime, nullable=False, default=datetime.now)  # Thời điểm tạo log

    # Quan hệ ngược tới đơn hàng
    order = relationship("Order", back_populates="logs")
