from datetime import datetime, timezone
from pathlib import Path

import requests

resp = requests.get("https://openphish.com/feed.txt", timeout=30)
resp.raise_for_status()
text = resp.text

stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H%MZ")
Path("data").mkdir(exist_ok=True)
path = Path("data") / f"feed-{stamp}.txt"
path.write_text(text, encoding="utf-8")
print(path)
