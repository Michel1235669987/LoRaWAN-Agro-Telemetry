import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
# Una ruta relativa se interpreta desde el proyecto server.
DB = ROOT / Path(os.getenv('LORA_DB_PATH') or 'data/field_tests.db').expanduser()
PORT = os.getenv('LORA_PORT') or None
BAUDRATE = int(os.getenv('LORA_BAUDRATE', '115200'))
RECEIVER_ID = 'FIELD-RX-01'
TIMEOUT = 15
