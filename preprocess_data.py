"""Clean UCI Online Retail II data and create an explicit business target."""
import re
from pathlib import Path
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
RAW_DATASET_PATH = DATA_DIR / "online_retail_II.xlsx"
LEGACY_RAW_DATASET_PATH = BASE_DIR / "global_superstore_raw.csv"
CLEAN_DATASET_PATH = DATA_DIR / "order_priority_dataset.csv"

def clean_text(value: object) -> str:
    if pd.isna(value):
        return ""
    return re.sub(r"\s+", " ", str(value).strip())

def _read_uci(path: Path) -> pd.DataFrame:
    sheets = pd.read_excel(path, sheet_name=None)
    raw = pd.concat(sheets.values(), ignore_index=True)
    raw.columns = [clean_text(c) for c in raw.columns]
    raw = raw.rename(columns={
        "Invoice": "InvoiceNo", "Price": "UnitPrice", "Customer ID": "CustomerID",
    })
    required = ["InvoiceNo", "Description", "Quantity", "InvoiceDate", "UnitPrice", "Country"]
    missing = [c for c in required if c not in raw.columns]
    if missing:
        raise ValueError(f"UCI workbook is missing columns: {missing}")
    return raw

def _read_legacy(path: Path) -> pd.DataFrame:
    raw = pd.read_csv(path, encoding="latin1")
    return pd.DataFrame({
        "InvoiceNo": raw["Order ID"], "Description": raw["Product Name"],
        "Quantity": raw["Quantity"], "InvoiceDate": raw["Order Date"],
        "UnitPrice": raw["Sales"] / raw["Quantity"].clip(lower=1),
        "CustomerID": raw.get("Customer ID", ""), "Country": raw["Country"],
    })

def preprocess_raw_dataset(raw_path: Path = RAW_DATASET_PATH, output_path: Path = CLEAN_DATASET_PATH) -> pd.DataFrame:
    if raw_path.exists():
        raw, source = _read_uci(raw_path), "UCI Online Retail II"
    elif LEGACY_RAW_DATASET_PATH.exists():
        raw, source = _read_legacy(LEGACY_RAW_DATASET_PATH), "legacy local dataset"
    else:
        raise FileNotFoundError(f"Không tìm thấy dữ liệu UCI: {raw_path}. Hãy chạy download_real_data.py")
    df = raw.copy()
    df["InvoiceNo"] = df["InvoiceNo"].astype(str).str.strip()
    df["Description"] = df["Description"].map(clean_text)
    df["Country"] = df["Country"].map(clean_text)
    df["Quantity"] = pd.to_numeric(df["Quantity"], errors="coerce")
    df["UnitPrice"] = pd.to_numeric(df["UnitPrice"], errors="coerce")
    df["InvoiceDate"] = pd.to_datetime(df["InvoiceDate"], errors="coerce")
    df = df.dropna(subset=["InvoiceNo", "Description", "Quantity", "UnitPrice", "InvoiceDate"])
    df = df[~df["InvoiceNo"].str.upper().str.startswith("C")]
    df = df[(df["Quantity"] > 0) & (df["UnitPrice"] > 0)].copy()
    df = df.drop_duplicates(subset=["InvoiceNo", "Description", "InvoiceDate", "Quantity", "UnitPrice"])
    df["line_total"] = (df["Quantity"] * df["UnitPrice"]).round(2)
    invoice_total = df.groupby("InvoiceNo")["line_total"].transform("sum")
    invoice_quantity = df.groupby("InvoiceNo")["Quantity"].transform("sum")
    # Use quantity as a currency-independent operational signal.  The amount
    # remains a secondary signal because UCI is recorded in GBP while the UI
    # may receive VND, USD, or another currency.
    high_value = invoice_total >= invoice_total.quantile(0.80)
    high_quantity = df["Quantity"] >= 10
    low_value = invoice_total <= invoice_total.quantile(0.20)
    low_quantity = df["Quantity"] <= 2
    df["priority"] = "Medium"
    df.loc[high_value | high_quantity, "priority"] = "High"
    df.loc[low_value & low_quantity, "priority"] = "Low"
    df["product_description"] = df.apply(lambda row: (
        f"{row['Description']} | Country: {row['Country']} | Quantity: {int(row['Quantity'])} | "
        f"Order Size: {'Bulk' if row['Quantity'] >= 10 else 'Standard' if row['Quantity'] >= 3 else 'Small'} | "
        f"Unit Price: {row['UnitPrice']:.2f} | Order Total: {invoice_total.loc[row.name]:.2f}"
    ), axis=1)
    customer = df["CustomerID"].fillna("").astype(str) if "CustomerID" in df else ""
    cleaned = pd.DataFrame({
        "order_code": df["InvoiceNo"], "order_date": df["InvoiceDate"].dt.strftime("%Y-%m-%d %H:%M:%S"),
        "customer_name": customer, "city": "", "country": df["Country"],
        "product_name": df["Description"], "product_description": df["product_description"],
        "category": "", "sub_category": "", "ship_mode": "", "segment": "",
        "price": df["UnitPrice"].round(2), "quantity": df["Quantity"].astype(int),
        "total": df["line_total"], "shipping_cost": 0.0, "priority": df["priority"],
    })
    output_path.parent.mkdir(parents=True, exist_ok=True)
    cleaned.to_csv(output_path, index=False, encoding="utf-8-sig")
    print(f"[Preprocess] Source: {source}; valid rows: {len(cleaned)}")
    print(f"[Preprocess] Target distribution:\n{cleaned['priority'].value_counts().to_string()}")
    print(f"[Preprocess] Saved: {output_path}")
    return cleaned

if __name__ == "__main__":
    preprocess_raw_dataset()
