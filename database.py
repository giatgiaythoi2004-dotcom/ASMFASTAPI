# ==============================================================================
# database.py - Cấu hình kết nối cơ sở dữ liệu (Supabase PostgreSQL / SQLite)
# ==============================================================================

import os  # Đọc biến môi trường (DATABASE_URL) từ hệ thống hoặc Vercel
from pathlib import Path  # Xử lý đường dẫn file an toàn

from dotenv import load_dotenv  # Tự động nạp biến môi trường từ file .env khi chạy local
from sqlalchemy import create_engine  # Tạo engine kết nối DB cho SQLAlchemy
from sqlalchemy.orm import declarative_base, sessionmaker  # Khai báo ORM model và tạo session làm việc với DB
from sqlalchemy.pool import NullPool  # Phù hợp transaction pooler của Supabase trên serverless

# Nạp các biến từ file .env (nếu có) vào os.environ
load_dotenv()

# Đường dẫn thư mục gốc dự án để đặt file SQLite local khi chưa cấu hình Supabase
BASE_DIR = Path(__file__).resolve().parent
DEFAULT_SQLITE_URL = f"sqlite:///{(BASE_DIR / 'orders.db').as_posix()}"

# Lấy chuỗi kết nối từ biến môi trường. DATABASE_URL là tên chuẩn trên Vercel;
# SUPABASE_DATABASE_URL được hỗ trợ thêm để dễ phân biệt khi chạy local.
DATABASE_URL = (
    os.getenv("DATABASE_URL", "").strip()
    or os.getenv("SUPABASE_DATABASE_URL", "").strip()
    or DEFAULT_SQLITE_URL
)

# Nếu người dùng dán nhầm cả "DATABASE_URL=" vào ô Value của Vercel,
# tự chuẩn hóa để function không bị crash ngay lúc import.
if DATABASE_URL.startswith("DATABASE_URL="):
    DATABASE_URL = DATABASE_URL.split("=", 1)[1].strip()
DATABASE_URL = DATABASE_URL.strip().strip('"').strip("'")

# Một số nền tảng trả về prefix "postgres://", cần đổi sang "postgresql://" cho SQLAlchemy 2.x
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

# SQLAlchemy 2.1 maps the bare ``postgresql://`` URL to the newer psycopg 3
# driver.  This project declares ``psycopg2-binary`` instead, so make the
# driver explicit.  Without this, importing the app fails on Vercel with
# ``ModuleNotFoundError: No module named 'psycopg'`` before any route runs.
if DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg2://", 1)

# Phân biệt cấu hình engine cho SQLite (local) và PostgreSQL (Supabase)
IS_SQLITE = DATABASE_URL.startswith("sqlite")
IS_POSTGRES = DATABASE_URL.startswith("postgresql")

if not (IS_SQLITE or IS_POSTGRES):
    raise RuntimeError(
        "DATABASE_URL phải bắt đầu bằng sqlite:// hoặc postgresql:// "
        "(Supabase dùng chuỗi PostgreSQL pooler)."
    )

if IS_SQLITE:
    # SQLite yêu cầu check_same_thread=False khi chạy cùng FastAPI nhiều luồng
    engine = create_engine(
        DATABASE_URL,
        connect_args={"check_same_thread": False},
    )
else:
    # Supabase transaction pooler (cổng 6543) đã có pool ở phía server.
    # NullPool tránh giữ connection giữa các invocation serverless của Vercel.
    is_transaction_pooler = ":6543/" in DATABASE_URL
    postgres_options = {"pool_pre_ping": True}
    if is_transaction_pooler or os.getenv("VERCEL", "").strip():
        postgres_options["poolclass"] = NullPool
    else:
        postgres_options.update({"pool_recycle": 300, "pool_size": 2, "max_overflow": 0})
    engine = create_engine(DATABASE_URL, **postgres_options)

# Tạo SessionLocal để mỗi request API/UI mở 1 phiên làm việc riêng với database
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Lớp cơ sở (Base) để các bảng trong models.py kế thừa
Base = declarative_base()
