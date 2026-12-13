"""Download the official UCI Online Retail II workbook."""
import io
import zipfile
from pathlib import Path
from urllib.request import Request, urlopen

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
URL = "https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip"

def download() -> Path:
    DATA_DIR.mkdir(exist_ok=True)
    target = DATA_DIR / "online_retail_II.xlsx"
    if target.exists():
        print(f"[Download] Already exists: {target}")
        return target
    request = Request(URL, headers={"User-Agent": "ASMFASTAPI-data-pipeline/1.0"})
    with urlopen(request, timeout=180) as response:
        payload = response.read()
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        workbook = next((n for n in archive.namelist() if n.lower().endswith(".xlsx")), None)
        if not workbook:
            raise RuntimeError("UCI archive did not contain an .xlsx workbook")
        target.write_bytes(archive.read(workbook))
    print(f"[Download] Saved {target} ({target.stat().st_size / 1024 / 1024:.1f} MB)")
    return target

if __name__ == "__main__":
    download()
