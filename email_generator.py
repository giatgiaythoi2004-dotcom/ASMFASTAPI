# ==============================================================================
# email_generator.py - Module 3: Tự động soạn email cho đơn priority "High"
# Sử dụng OpenAI API và chạy nền qua FastAPI BackgroundTasks, lưu vào OrderLogs
# ==============================================================================

import logging  # Ghi log hệ thống khi gọi OpenAI hoặc lưu OrderLogs
import os  # Đọc biến môi trường OPENAI_API_KEY

from openai import OpenAI  # Thư viện chính thức của OpenAI

from database import SessionLocal  # Mở DB session riêng cho tác vụ chạy nền
import models  # Bảng Order và OrderLog (order_logs)

logger = logging.getLogger("order_ai")


def generate_high_priority_email(
    order_id: int,
    customer_name: str,
    product_summary: str,
    total: float,
) -> tuple[str, str, str]:
    """Gọi OpenAI API để soạn tiêu đề & nội dung email xác nhận cho đơn hàng High."""
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    subject = f"[ƯU TIÊN CAO] Xác nhận xử lý đơn hàng #{order_id}"

    # Nếu chưa cấu hình OPENAI_API_KEY, dùng mẫu dự phòng để hệ thống vẫn chạy ổn định
    if not api_key:
        logger.warning("Chưa cấu hình OPENAI_API_KEY -> dùng mẫu email dự phòng cho đơn #%s", order_id)
        body = (
            f"Kính gửi Quý khách {customer_name},\n\n"
            f"Đơn hàng #{order_id} ({product_summary}) với tổng giá trị {total:,.2f} "
            f"đã được hệ thống phân loại ở mức ƯU TIÊN CAO (High).\n"
            f"Đội ngũ vận hành đang xử lý và đóng gói hỏa tốc để giao tới Quý khách trong thời gian sớm nhất.\n\n"
            f"Trân trọng,\nBộ phận Chăm sóc Khách hàng"
        )
        return subject, body, "fallback-template"

    try:
        # Khởi tạo client OpenAI bằng OPENAI_API_KEY từ biến môi trường
        # Giới hạn thời gian để BackgroundTasks không giữ worker Vercel quá lâu
        # khi OpenAI đang chậm hoặc mạng tạm thời không khả dụng.
        client = OpenAI(api_key=api_key, timeout=15.0, max_retries=1)
        prompt = (
            f"Hãy viết một email ngắn gọn, chuyên nghiệp bằng tiếng Việt gửi khách hàng '{customer_name}' "
            f"để xác nhận đơn hàng #{order_id} (sản phẩm: {product_summary}, tổng tiền: {total:,.2f}) "
            f"đã được xếp vào diện ưu tiên cao (High Priority) và đang được xử lý giao nhanh."
        )
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": "Bạn là trợ lý chăm sóc khách hàng thương mại điện tử chuyên nghiệp."},
                {"role": "user", "content": prompt},
            ],
            temperature=0.5,
            max_tokens=300,
        )
        body = (response.choices[0].message.content or "").strip()
        logger.info("Đã soạn email bằng OpenAI cho đơn hàng #%s", order_id)
        return subject, body, "openai"
    except Exception as exc:
        # Nếu OpenAI API gặp lỗi mạng/quota, ghi log và dùng mẫu dự phòng
        logger.error("Lỗi khi gọi OpenAI API cho đơn #%s: %s", order_id, exc)
        body = (
            f"Kính gửi Quý khách {customer_name},\n\n"
            f"Đơn hàng #{order_id} ({product_summary}) đang được ưu tiên xử lý (High Priority).\n"
            f"Chúng tôi sẽ sớm cập nhật mã vận đơn tới Quý khách.\n\nTrân trọng."
        )
        return subject, body, "fallback-template"


def process_high_priority_email_task(order_id: int) -> None:
    """Tác vụ BackgroundTasks: Lấy thông tin đơn hàng High, soạn email và lưu vào OrderLogs."""
    db = SessionLocal()
    try:
        # Truy vấn lại đơn hàng từ DB trong session riêng của background task
        order = db.query(models.Order).filter(models.Order.id == order_id).first()
        if order is None:
            logger.warning("BackgroundTask: Không tìm thấy đơn hàng #%s", order_id)
            return

        customer_name = order.customer.name if order.customer else "Quý khách"
        product_names = [
            f"{item.product.name} (x{item.quantity})"
            for item in order.items
            if item.product is not None
        ]
        product_summary = ", ".join(product_names) or "Sản phẩm đơn hàng"

        # Gọi hàm soạn email (OpenAI hoặc fallback)
        subject, body, provider = generate_high_priority_email(
            order_id=order.id,
            customer_name=customer_name,
            product_summary=product_summary,
            total=float(order.total),
        )

        # Lưu kết quả soạn thảo vào bảng order_logs (OrderLogs)
        log_entry = models.OrderLog(
            order_id=order.id,
            customer_name=customer_name,
            priority=order.priority,
            email_subject=subject,
            email_body=body,
            ai_provider=provider,
        )
        db.add(log_entry)
        db.commit()
        logger.info("Đã lưu OrderLog cho đơn #%s (provider=%s)", order.id, provider)
    except Exception as exc:
        db.rollback()
        logger.error("Lỗi BackgroundTask lưu OrderLogs cho đơn #%s: %s", order_id, exc)
    finally:
        db.close()
