# Order AI FastAPI

Ứng dụng quản lý đơn hàng bằng FastAPI, SQLAlchemy, Logistic Regression/TF-IDF và BackgroundTasks tạo email cho đơn hàng High.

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
OPENAI_API_KEY=...
API_KEY=...
```

Không commit `.env` hoặc secret vào repository. `DATABASE_URL` và `OPENAI_API_KEY` phải được nhập trong Vercel Project Settings > Environment Variables cho Production/Preview/Development phù hợp.

## Deploy Vercel

Import repository vào Vercel, giữ `vercel.json` ở thư mục gốc, sau đó thêm ba biến môi trường ở trên. Kiểm tra:

- `/health` trả về `status: ok` và `database: postgresql (supabase)`.
- Gọi `/seed?limit=30` kèm header `X-API-Key` một lần nếu cần dữ liệu mẫu.
- Mở `/orders/ui` để sử dụng giao diện CRUD.

Các endpoint JSON có bảo vệ `X-API-Key`; giao diện HTML vẫn mở để thao tác trực tiếp.
