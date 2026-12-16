import csv
import random
from pathlib import Path

SOURCE = Path("external/top-1m.csv")
OUT = Path("benign_hosts.txt")
TOP_N = 100_000  # สุ่มจากอันดับ 1..TOP_N
SAMPLE_SIZE = 2000

domains = []
with SOURCE.open(encoding="utf-8", newline="") as f:
    for rank, domain in csv.reader(f):
        if int(rank) <= TOP_N:
            domains.append(domain.strip().lower())

random.seed(42)
picked = random.sample(domains, SAMPLE_SIZE)

OUT.write_text("\n".join(picked) + "\n", encoding="utf-8")
print(OUT, len(picked))
