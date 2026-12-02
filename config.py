from pathlib import Path

ROOT = Path(__file__).resolve().parent
COMPANIES = {
    "reliance": ("Reliance Industries", ("RELIANCE.NS",), ("reliance industries", "reliance retail", "ril", "jio platforms")),
    "tcs": ("Tata Consultancy Services", ("TCS.NS",), ("tcs", "tata consultancy")),
    "infy": ("Infosys", ("INFY.NS",), ("infosys",)),
    "hdfc": ("HDFC Bank", ("HDFCBANK.NS",), ("hdfc bank", "hdfcbank")),
    "icici": ("ICICI Bank", ("ICICIBANK.NS",), ("icici bank", "icicibank")),
    "tata": ("Tata Motors", ("TMPV.NS",), ("tata motors", "tata passenger", "tmpv")),
    "sbi": ("State Bank of India", ("SBIN.NS",), ("state bank of india", "sbi", "sbin")),
}
PERIODS = {"1m": 1, "3m": 3, "6m": 6, "1y": 12, "2y": 24, "5y": 60}
HORIZONS = (1, 5, 10)
IST = "Asia/Kolkata"
