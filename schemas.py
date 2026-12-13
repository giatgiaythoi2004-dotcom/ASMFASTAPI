# ==============================================================================
# schemas.py - Định nghĩa Pydantic schemas kiểm tra dữ liệu đầu vào / đầu ra API
# ==============================================================================

from datetime import datetime  # Kiểu ngày giờ chuẩn cho order_date
from typing import Literal  # Giới hạn giá trị hợp lệ cho nhãn priority

from pydantic import BaseModel, ConfigDict, Field  # Lớp cơ sở và ràng buộc validation dữ liệu

# Nhãn priority chuẩn lưu trong database và trả về cho client
PriorityLevel = Literal["High", "Medium", "Low"]
# Nhãn đầu vào khi tạo đơn: cho phép "Auto" để hệ thống tự dự đoán bằng mô hình AI
PriorityInput = Literal["Auto", "High", "Medium", "Low"]


class OrderItemInput(BaseModel):
    category: str = ""
    sub_category: str = ""
    ship_mode: str = ""
    segment: str = ""
    shipping_cost: float | None = Field(None, ge=0)
    """Dữ liệu từng sản phẩm khi gửi request tạo đơn qua POST /orders."""
    product_id: int | None = None  # Nếu truyền ID có sẵn sẽ cập nhật/tái sử dụng sản phẩm đó
    product_name: str = Field(..., min_length=1)  # Tên sản phẩm (không được rỗng)
    product_description: str = ""  # Mô tả sản phẩm (dùng để AI dự đoán priority)
    quantity: int = Field(..., gt=0)  # Số lượng phải lớn hơn 0
    price: float = Field(..., ge=0)  # Đơn giá phải >= 0


class OrderCreate(BaseModel):
    """Dữ liệu đầu vào khi tạo đơn hàng mới qua API JSON."""
    customer_id: int | None = None  # ID khách hàng (nếu đã có)
    customer_name: str = Field(..., min_length=1)  # Tên khách hàng (bắt buộc)
    customer_mobile: str = "0000000000"  # Số điện thoại mặc định nếu không nhập
    customer_address: str = "Chưa cập nhật"  # Địa chỉ mặc định nếu không nhập
    items: list[OrderItemInput] = Field(..., min_length=1)  # Danh sách sản phẩm (ít nhất 1 món)
    order_date: datetime | None = None  # Ngày đặt (nếu None sẽ lấy thời gian hiện tại)
    priority: PriorityInput = "Auto"  # Mặc định "Auto" để AI tự phân loại High/Medium/Low
    status: str = "Pending"  # Trạng thái ban đầu của đơn hàng


class OrderUpdate(BaseModel):
    """Dữ liệu đầu vào khi cập nhật đơn hàng qua PUT /orders/{order_id}."""
    customer_name: str = Field(..., min_length=1)  # Tên khách hàng
    customer_mobile: str = "0000000000"  # Số điện thoại
    customer_address: str = "Chưa cập nhật"  # Địa chỉ
    product: str = Field(..., min_length=1)  # Tên sản phẩm chính
    product_description: str = ""  # Mô tả sản phẩm
    quantity: int = Field(1, gt=0)  # Số lượng (> 0)
    unit_price: float | None = Field(None, ge=0)  # Đơn giá (tùy chọn)
    total: float | None = Field(None, ge=0)  # Tổng tiền (tùy chọn)
    order_date: datetime | None = None  # Ngày đặt hàng
    priority: PriorityLevel = "Medium"  # Mức ưu tiên sau khi cập nhật
    status: str = "Pending"  # Trạng thái đơn hàng


class OrderItemOut(BaseModel):
    """Dữ liệu chi tiết 1 sản phẩm trả về trong response đơn hàng."""
    id: int
    order_id: int
    product_id: int
    product_name: str
    product_description: str
    quantity: int
    price: float


class OrderOut(BaseModel):
    """Dữ liệu đơn hàng đầy đủ trả về cho API JSON và giao diện."""
    order_id: int
    customer_id: int
    customer_name: str
    customer_mobile: str
    customer_address: str
    total: float
    product: str
    order_date: datetime
    product_description: str
    priority: PriorityLevel
    status: str
    items: list[OrderItemOut] = []


class PriorityPredictRequest(BaseModel):
    product_name: str = ""
    category: str = ""
    sub_category: str = ""
    ship_mode: str = ""
    segment: str = ""
    shipping_cost: float | None = Field(None, ge=0)
    quantity: int = Field(1, gt=0)
    unit_price: float = Field(0, ge=0)
    order_total: float | None = Field(None, ge=0)
    country: str = ""
    """Request body cho API dự đoán priority riêng lẻ."""
    product_description: str = Field(..., min_length=1)  # Mô tả sản phẩm cần dự đoán


class PriorityPredictResponse(BaseModel):
    """Response trả về nhãn dự đoán và độ tự tin (xác suất) cho từng lớp."""
    product_description: str
    predicted_priority: PriorityLevel
    confidence: dict[str, float]


class OrderLogOut(BaseModel):
    """Response trả về lịch sử email AI đã soạn trong bảng OrderLogs."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    order_id: int
    customer_name: str
    priority: str
    email_subject: str
    email_body: str
    ai_provider: str
    created_at: datetime
