# ==============================================================================
# train_model.py - Huấn luyện mô hình Logistic Regression dự đoán độ ưu tiên
# Gọi bước tiền xử lý từ preprocess_data.py trước khi vector hóa TF-IDF & train
# ==============================================================================

import pickle  # Lưu và đọc mô hình đã huấn luyện dưới dạng file .pkl
from pathlib import Path  # Xử lý đường dẫn file an toàn trên Windows/Linux/Vercel
import pandas as pd

from sklearn.feature_extraction.text import TfidfVectorizer  # Vector hóa văn bản product_description
from sklearn.linear_model import LogisticRegression  # Thuật toán phân loại Logistic Regression
from sklearn.metrics import accuracy_score, classification_report  # Đánh giá mô hình
from sklearn.model_selection import train_test_split  # Chia dữ liệu train / test
from sklearn.pipeline import Pipeline  # Gộp TF-IDF và Logistic Regression thành 1 pipeline

from preprocess_data import CLEAN_DATASET_PATH, preprocess_raw_dataset

# Đường dẫn thư mục gốc chứa file hiện tại
BASE_DIR = Path(__file__).resolve().parent
# Đường dẫn lưu file mô hình .pkl
MODEL_PATH = BASE_DIR / "priority_model.pkl"


def train_and_save() -> None:
    """Tiền xử lý dữ liệu thật, vector hóa TF-IDF, huấn luyện Logistic Regression và lưu .pkl."""
    # Bước 1: Đọc dữ liệu UCI thật và tạo nhãn nghiệp vụ minh bạch.
    df = preprocess_raw_dataset(output_path=CLEAN_DATASET_PATH)
    print("[Train] Target distribution:\n", df["priority"].value_counts().to_string())

    # Giới hạn 250k dòng giúp deploy/local train ổn định nhưng vẫn đủ dữ liệu đa dạng.
    if len(df) > 250_000:
        parts = []
        for label, group in df.groupby("priority"):
            parts.append(group.sample(
                n=min(len(group), max(1, int(250_000 * len(group) / len(df)))),
                random_state=42,
            ))
        df = pd.concat(parts, ignore_index=True)
    # Bước 2: Tách đặc trưng văn bản (X) và nhãn mục tiêu (y)
    X = df["product_description"]
    y = df["priority"]

    # Bước 3: Chia 80% train - 20% test có giữ nguyên tỷ lệ các lớp (stratify=y)
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42, stratify=y
    )

    # Bước 4: Xây dựng Pipeline gồm:
    # - TfidfVectorizer: biến product_description thành ma trận số TF-IDF (1-gram và 2-gram)
    # - LogisticRegression: mô hình phân loại đa lớp (High / Medium / Low)
    pipeline = Pipeline(
        [
            ("tfidf", TfidfVectorizer(ngram_range=(1, 2), max_features=5000)),
            ("clf", LogisticRegression(max_iter=1000, class_weight="balanced", random_state=42)),
        ]
    )

    # Bước 5: Huấn luyện mô hình trên tập train
    pipeline.fit(X_train, y_train)

    # Bước 6: Đánh giá độ chính xác trên tập test
    y_pred = pipeline.predict(X_test)
    acc = accuracy_score(y_test, y_pred)
    print(f"\n[Train] Test Accuracy: {acc:.4f}")
    print("\n[Train] Classification Report:\n", classification_report(y_test, y_pred, zero_division=0))

    # Bước 7: Lưu toàn bộ Pipeline ra file priority_model.pkl
    with open(MODEL_PATH, "wb") as f:
        pickle.dump(pipeline, f)
    print(f"[Train] Saved model: {MODEL_PATH}")


if __name__ == "__main__":
    train_and_save()
