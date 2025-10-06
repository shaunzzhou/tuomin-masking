from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
SAMPLES_DIR = DATA_DIR / "samples"
DEV_OUTPUT_DIR = DATA_DIR / "dev_outputs"
DEBUG_DIR = DATA_DIR / "debug"
UPLOADS_DIR = DATA_DIR / "uploads"
OUTPUTS_DIR = DATA_DIR / "outputs"

DEV_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
DEBUG_DIR.mkdir(parents=True, exist_ok=True)

__all__ = [
    "PROJECT_ROOT",
    "DATA_DIR",
    "SAMPLES_DIR",
    "DEV_OUTPUT_DIR",
    "DEBUG_DIR",
    "UPLOADS_DIR",
    "OUTPUTS_DIR",
]
