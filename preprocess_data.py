# ==============================================================================
# preprocess_data.py - Tiền xử lý dữ liệu thực tế từ Global Superstore CSV
# Thực hiện: làm sạch giá trị thiếu/trùng lặp, chuẩn hóa văn bản & nhãn priority
# ==============================================================================

import re  # Dùng biểu thức chính quy để làm sạch khoảng trắng và ký tự thừa
from pathlib import Path  # Xử lý đường dẫn file an toàn

import pandas as pd  # Thư viện xử lý dữ liệu bảng (CSV)

# Đường dẫn thư mục gốc dự án
BASE_DIR = Path(__file__).resolve().parent
# File dữ liệu thô tải từ nguồn thực tế (Global Superstore - 1000 dòng)
RAW_DATASET_PATH = BASE_DIR / "global_superstore_raw.csv"
# File dữ liệu sạch sau khi tiền xử lý, sẵn sàng cho train_model.py và seed_data.py
CLEAN_DATASET_PATH = BASE_DIR / "order_priority_dataset.csv"


def clean_text(value: object) -> str:
    """Làm sạch chuỗi văn bản: bỏ khoảng trắng thừa và ký tự xuống dòng."""
    if pd.isna(value):  # Nếu giá trị bị thiếu (NaN) thì trả về chuỗi rỗng
        return ""
    text = str(value).strip()  # Chuyển về chuỗi và cắt khoảng trắng đầu/cuối
    text = re.sub(r"\s+", " ", text)  # Gộp nhiều khoảng trắng/tab/xuống dòng thành 1 dấu cách
    return text


def map_priority(raw_priority: object) -> str:
    """Chuẩn hóa nhãn Order Priority thực tế (Critical/High/Medium/Low) về 3 lớp."""
    value = clean_text(raw_priority).lower()
    if value in ("critical", "high"):  # Gộp Critical và High thành mức ưu tiên cao (High)
        return "High"
    if value == "medium":  # Giữ nguyên Medium
        return "Medium"
    return "Low"  # Các trường hợp còn lại (Low) đưa về Low


def preprocess_raw_dataset(
    raw_path: Path = RAW_DATASET_PATH,
    output_path: Path = CLEAN_DATASET_PATH,
) -> pd.DataFrame:
    """Đọc dữ liệu thô, làm sạch, trích xuất đặc trưng văn bản và lưu CSV chuẩn hóa."""
    if not raw_path.exists():
        raise FileNotFoundError(f"Không tìm thấy file dữ liệu thô: {raw_path}")

    # Bước 1: Đọc file CSV thực tế (encoding latin1 để tránh lỗi ký tự đặc biệt)
    raw_df = pd.read_csv(raw_path, encoding="latin1")
    initial_rows = len(raw_df)

    # Bước 2: Loại bỏ các dòng thiếu thông tin cốt lõi (tên sản phẩm hoặc nhãn priority)
    df = raw_df.dropna(subset=["Product Name", "Order Priority"]).copy()

    # Bước 3: Loại bỏ các dòng trùng lặp hoàn toàn theo Order ID + Product ID (nếu có)
    if "Order ID" in df.columns and "Product ID" in df.columns:
        df = df.drop_duplicates(subset=["Order ID", "Product ID"])

    # Bước 4: Điền giá trị mặc định cho các cột có thể bị thiếu dữ liệu
    df["City"] = df["City"].apply(clean_text)
    df["Country"] = df["Country"].apply(clean_text)
    df["Category"] = df["Category"].apply(clean_text)
    df["Sub-Category"] = df["Sub-Category"].apply(clean_text)
    df["Ship Mode"] = df["Ship Mode"].apply(clean_text)
    df["Segment"] = df["Segment"].apply(clean_text)
    df["Product Name"] = df["Product Name"].apply(clean_text)
    df["Customer Name"] = df["Customer Name"].apply(clean_text)

    # Bước 5: Ép kiểu số và xử lý giá trị bất thường cho Sales, Quantity, Shipping Cost
    df["Sales"] = pd.to_numeric(df["Sales"], errors="coerce").fillna(0.0).clip(lower=0.0)
    df["Quantity"] = pd.to_numeric(df["Quantity"], errors="coerce").fillna(1).astype(int).clip(lower=1)
    df["Shipping Cost"] = pd.to_numeric(df["Shipping Cost"], errors="coerce").fillna(0.0).clip(lower=0.0)

    # Bước 6: Chuẩn hóa nhãn đầu ra priority về 3 mức High / Medium / Low
    df["priority"] = df["Order Priority"].apply(map_priority)

    # Bước 7: Tạo cột product_description giàu ngữ cảnh để TfidfVectorizer trích xuất đặc trưng
    df["product_description"] = df.apply(
        lambda row: (
            f"{row['Product Name']} | Category: {row['Category']} - {row['Sub-Category']} "
            f"| Ship Mode: {row['Ship Mode']} | Segment: {row['Segment']} "
            f"| Shipping Cost: {row['Shipping Cost']:.2f}"
        ),
        axis=1,
    )

    # Bước 8: Đóng gói bảng dữ liệu sạch với các cột chuẩn hóa
    cleaned_df = pd.DataFrame(
        {
            "order_code": df["Order ID"].astype(str),
            "order_date": df["Order Date"].astype(str),
            "customer_name": df["Customer Name"],
            "city": df["City"],
            "country": df["Country"],
            "product_name": df["Product Name"],
            "product_description": df["product_description"],
            "category": df["Category"],
            "sub_category": df["Sub-Category"],
            "ship_mode": df["Ship Mode"],
            "price": (df["Sales"] / df["Quantity"]).round(2),
            "quantity": df["Quantity"],
            "total": df["Sales"].round(2),
            "shipping_cost": df["Shipping Cost"].round(2),
            "priority": df["priority"],
        }
    )

    # Bước 9: Lưu file CSV đã làm sạch ra đĩa
    cleaned_df.to_csv(output_path, index=False, encoding="utf-8-sig")
    # Dùng ASCII trong log để script chạy được cả trên Windows console cp1252.
    print(f"[Preprocess] Raw rows: {initial_rows} -> cleaned rows: {len(cleaned_df)}")
    print(f"[Preprocess] Saved cleaned dataset: {output_path}")
    return cleaned_df


if __name__ == "__main__":
    preprocess_raw_dataset()
