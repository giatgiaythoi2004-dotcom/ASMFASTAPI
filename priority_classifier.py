# ==============================================================================
# priority_classifier.py - Đóng gói việc load model .pkl và dự đoán priority
# ==============================================================================

from pathlib import Path  # Xử lý đường dẫn file model an toàn trên mọi môi trường (Local/Vercel)
import pickle  # Nạp mô hình scikit-learn đã lưu ở định dạng .pkl
from typing import Literal  # Khai báo kiểu trả về chuẩn High / Medium / Low

# Kiểu nhãn ưu tiên hợp lệ
PriorityLevel = Literal["High", "Medium", "Low"]

# Đường dẫn tới file mô hình Logistic Regression đã huấn luyện
MODEL_PATH = Path(__file__).resolve().parent / "priority_model.pkl"
# Giá trị xác suất dự phòng khi chưa có file model hoặc mô tả bị rỗng
_DEFAULT_CONFIDENCE = {"High": 0.0, "Medium": 1.0, "Low": 0.0}

# Load mô hình 1 lần duy nhất khi module được import để tối ưu tốc độ xử lý request
_model = None
if MODEL_PATH.exists():
    with open(MODEL_PATH, "rb") as f:
        _model = pickle.load(f)


def is_model_loaded() -> bool:
    """Kiểm tra xem file priority_model.pkl đã được nạp thành công chưa."""
    return _model is not None


def predict_order_priority_with_confidence(
    product_description: str,
) -> tuple[PriorityLevel, dict[str, float]]:
    """Dự đoán nhãn priority (High / Medium / Low) kèm xác suất từng lớp."""
    # Làm sạch chuỗi mô tả đầu vào
    text = (product_description or "").strip()
    # Nếu thiếu model hoặc mô tả trống, trả về mức Medium an toàn
    if _model is None or not text:
        return "Medium", dict(_DEFAULT_CONFIDENCE)

    # Gọi pipeline (TF-IDF + Logistic Regression) dự đoán nhãn
    label = str(_model.predict([text])[0])
    # Lấy xác suất dự đoán cho từng nhãn (High, Medium, Low)
    probs = _model.predict_proba([text])[0]
    confidence = {
        str(cls): round(float(prob), 4)
        for cls, prob in zip(_model.classes_, probs)
    }

    # Đảm bảo nhãn trả về luôn nằm trong 3 giá trị hợp lệ
    if label not in ("High", "Medium", "Low"):
        label = "Medium"
    return label, confidence


def predict_order_priority(product_description: str) -> PriorityLevel:
    """Hàm rút gọn: chỉ trả về nhãn priority (High / Medium / Low) từ mô tả sản phẩm."""
    label, _ = predict_order_priority_with_confidence(product_description)
    return label
