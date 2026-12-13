# Order AI FastAPI

Ứng dụng quản lý đơn hàng bằng FastAPI, SQLAlchemy và Logistic Regression/TF-IDF.

## Dữ liệu và mô hình

Ứng dụng sử dụng dữ liệu giao dịch thật **UCI Online Retail II** (hơn 1 triệu dòng,
CC BY 4.0): https://archive.ics.uci.edu/dataset/502/online+retail+ii.
Nguồn này không có nhãn ưu tiên. Pipeline tạo nhãn nghiệp vụ minh bạch từ tổng tiền
và số lượng theo hóa đơn: nhóm cao nhất là `High`, nhóm thấp nhất là `Low`, còn lại
là `Medium`. Đây là nhãn suy luận phục vụ vận hành, không phải nhãn gốc của UCI.

Tải dữ liệu, tiền xử lý và train lại:

```powershell
.\.venv\Scripts\python.exe download_real_data.py
.\.venv\Scripts\python.exe train_model.py
```

`/seed?limit=30` sẽ lấy dữ liệu đã làm sạch và gom các dòng cùng hóa đơn thành một
đơn hàng. Giao diện và API đã dùng tiếng Việt; nút AI nhận thêm số lượng, đơn giá
và tổng tiền để dự đoán phù hợp với target mới.

## Chạy local

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn main:app --reload
```

Khi chưa có `DATABASE_URL`, ứng dụng dùng SQLite `orders.db`. Có thể gọi `http://127.0.0.1:8000/seed?limit=30` để nạp dữ liệu mẫu.

## Kết nối Supabase

1. Tạo project Supabase và lấy chuỗi **Transaction pooler** ở cổng `6543` trong Connect.
2. Chạy file [`supabase_schema.sql`](supabase_schema.sql) trong Supabase SQL Editor.
3. Đặt biến môi trường:

```text
DATABASE_URL=postgresql://postgres.PROJECT_REF:PASSWORD@aws-0-REGION.pooler.supabase.com:6543/postgres?sslmode=require
API_KEY=...
```

Không commit `.env` hoặc secret vào repository. `DATABASE_URL` và `API_KEY` phải được nhập trong Vercel Project Settings > Environment Variables cho Production/Preview/Development phù hợp.

## Deploy Vercel

Import repository vào Vercel, giữ `vercel.json` ở thư mục gốc, sau đó thêm ba biến môi trường ở trên. Kiểm tra:

- `/health` trả về `status: ok` và `database: postgresql (supabase)`.
- Gọi `/seed?limit=30` kèm header `X-API-Key` một lần nếu cần dữ liệu mẫu.
- Mở `/orders/ui` để sử dụng giao diện CRUD.

Các endpoint JSON có bảo vệ `X-API-Key`; giao diện HTML vẫn mở để thao tác trực tiếp.
