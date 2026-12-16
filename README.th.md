# phishwatch-pipeline

[English](README.md) | **ภาษาไทย**

Data pipeline ขนาดเล็กที่เก็บ feed ฟรีของ [OpenPhish](https://openphish.com/) วันละ 2 รอบ นำเข้า [DuckDB](https://duckdb.org/) เพื่อวัดว่าแต่ละ host ฟิชชิ่งอยู่ในรายการนานกี่วัน และทดสอบว่า classifier ที่ดูจากชื่อ host ทำงานแย่ลงกับข้อมูลวันใหม่ๆ หรือไม่ (concept drift คือการที่ลักษณะข้อมูลเปลี่ยนไปตามเวลา จนโมเดลที่เทรนจากข้อมูลเก่าแม่นน้อยลง)

> **repo นี้ไม่มีข้อมูล** [เงื่อนไขของ OpenPhish](https://openphish.com/terms.html) อนุญาตให้ใช้เพื่อส่วนตัวและงานวิจัย แต่ห้ามเผยแพร่ feed ต่อ repo สาธารณะนี้จึงมีเฉพาะโค้ด ถ้าจะรัน ให้ดึง feed ของคุณเอง (ดู [เริ่มต้นใช้งาน](#เริ่มต้นใช้งาน))

## ทำงานอย่างไร

1. **เก็บ**: `fetch_feed.py` โหลด feed แล้วบันทึกเป็นไฟล์ข้อความดิบ `data/feed-YYYY-MM-DDTHHMMZ.txt` (เวลา UTC) ไฟล์ดิบคือข้อมูลหลัก (source of truth)
2. **นำเข้า**: `build_db.py` นำเข้า DuckDB เฉพาะไฟล์ใหม่ ตาราง `checklist` จดว่านำเข้าไฟล์ไหนแล้ว และ `INSERT ... ON CONFLICT DO NOTHING` ทำให้รันซ้ำได้โดยข้อมูลไม่ซ้ำ (idempotent)
3. **วัดอายุ**: `host_lifetimes.py` คำนวณต่อ host ได้แก่ `first_seen`, `last_seen`, `days_seen`, `still_listed`
4. **วัด drift**: `train.py` เทรน RandomForest (แยก host ฟิชชิ่งกับ host ปกติ) แล้วเทียบการแบ่งข้อมูล 2 แบบ
   - **แบ่งสุ่ม (random split)**: ปนทุกวันเข้าด้วยกัน ใช้เป็น baseline
   - **แบ่งตามเวลา (time split)**: เทรนด้วยวันเก่า ทดสอบด้วยวันใหม่

   ส่วนต่างของคะแนนสองแบบคือขนาดของ drift โดยประมาณ สคริปต์ยังแสดง feature importance และ ablation (ตัด feature ออกทีละตัวแล้วดูว่าคะแนนเปลี่ยนแค่ไหน)

```
งานตั้งเวลา (วันละ 2 รอบ)
  └─ fetch_feed.py      →  data/feed-<เวลา UTC>.txt

บนเครื่อง ตอนวิเคราะห์
  └─ build_db.py        →  phishwatch.duckdb (นำเข้าเฉพาะไฟล์ใหม่)
  └─ host_lifetimes.py  →  อายุของแต่ละ host
  └─ make_benign.py     →  benign_hosts.txt (จาก Tranco ทำครั้งเดียว)
  └─ train.py           →  เทียบแบ่งสุ่มกับแบ่งตามเวลา, drift, ablation
```

## ไฟล์

| ไฟล์ | หน้าที่ |
|---|---|
| `fetch_feed.py` | โหลด feed แล้วเขียนไฟล์ snapshot หนึ่งไฟล์ลง `data/` ไม่แตะฐานข้อมูล |
| `build_db.py` | นำไฟล์ที่ยังไม่เคยนำเข้าใส่ตาราง `urls` และจดชื่อไฟล์ลง `checklist` |
| `host_lifetimes.py` | สรุป 1 แถวต่อ host: `first_seen`, `last_seen`, `days_seen`, `still_listed` |
| `features.py` | `host_features(host)` → `length`, `digits`, `hyphens`, `vowel_ratio` |
| `make_benign.py` | สุ่ม 2,000 โดเมนจาก Tranco top 100k (seed 42) เขียนลง `benign_hosts.txt` |
| `train.py` | เทรนและประเมิน classifier ทั้งแบบแบ่งสุ่มและแบ่งตามเวลา |
| `examples/fetch-workflow.yml` | ตั้งเวลารันบน GitHub Actions สำหรับ repo **private** (ดูด้านล่าง) |
| `.github/workflows/ci.yml` | CI ของ repo นี้: ติดตั้ง dependency และตรวจว่าโค้ด compile ได้ ไม่ดาวน์โหลดข้อมูล |

## โครงสร้างข้อมูล

ตาราง `urls` เก็บ 1 แถวต่อ 1 URL ต่อ 1 วันที่เห็น

| คอลัมน์ | ชนิด | ความหมาย |
|---|---|---|
| `url` | `VARCHAR` | URL จาก feed |
| `fetched_date` | `DATE` | วันของ snapshot (เอาจากชื่อไฟล์) |
| `host` | `VARCHAR` | `urlparse(url).hostname` |

Primary key คือ `(url, fetched_date)`

ตาราง `checklist`: `filename VARCHAR PRIMARY KEY`, `loaded_at TIMESTAMP` (UTC)

**นิยามอายุของ host**

- `days_seen` นับเฉพาะวันที่ host ปรากฏใน snapshot จริง วันที่ไม่ได้รันจะไม่ถูกนับ
- `still_listed = true` แปลว่า host ยังอยู่ใน snapshot ล่าสุด อายุของมันจึงยังไม่จบ (right-censored) ไม่ควรเอาไปเฉลี่ยรวมกับ host ที่หลุดจากรายการแล้ว

## เริ่มต้นใช้งาน

ใช้ Python 3.12 ขึ้นไป

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python fetch_feed.py             # ดึง snapshot ของคุณเองลง data/
python build_db.py               # นำเข้าไฟล์ใหม่ลง phishwatch.duckdb
python host_lifetimes.py         # ดูอายุของแต่ละ host
```

ถ้าจะใช้ classifier ต้องมีรายชื่อ host ปกติ และ snapshot อย่างน้อย 2 วัน

1. โหลดไฟล์ CSV top-1M ของ [Tranco](https://tranco-list.eu/) ไว้ที่ `external/top-1m.csv`
2. `python make_benign.py`
3. `python train.py`

`data/`, `*.duckdb`, `external/` และ `benign_hosts.txt` อยู่ใน `.gitignore` จึงไม่ถูก commit ขึ้น repo นี้

## รันอัตโนมัติตามเวลา

`examples/fetch-workflow.yml` รัน `fetch_feed.py` เวลา 01:17 และ 12:17 UTC (08:17 และ 19:17 เวลาไทย) แล้ว **commit snapshot เข้า repo** จึงไม่ได้วางไว้ใน `.github/workflows/` ของ repo นี้ เพราะใน repo สาธารณะจะเท่ากับเผยแพร่ข้อมูลของ OpenPhish ต่อ

ถ้าจะเก็บข้อมูลอัตโนมัติ ให้คัดลอกไฟล์นี้ไปเป็น `.github/workflows/fetch.yml` ใน repo **private** ของคุณเอง แล้วลบ `data/` ออกจาก `.gitignore` ใน repo นั้น (ตั้งนาทีที่ 17 แทนนาทีที่ 0 เพราะ GitHub มักข้ามงานตั้งเวลาช่วงต้นชั่วโมงที่คิวแน่น)

## ผลที่พบ (เชิงคุณภาพ)

จาก snapshot ประมาณหนึ่งสัปดาห์

- แบบแบ่งตามเวลาได้คะแนนต่ำกว่าแบบแบ่งสุ่มเล็กน้อย แปลว่ามีสัญญาณ drift เล็กๆ แต่ test set ยังเล็กเกินจะสรุปได้แน่นอน
- `length` เป็น feature ที่สำคัญที่สุดอย่างชัดเจน บาง feature ให้ข้อมูลซ้อนกัน ตัดออกตัวเดียวคะแนนจึงแทบไม่เปลี่ยน
- host จำนวนมากปรากฏแค่ snapshot เดียว ขณะที่บางตัวอยู่ในรายการตลอดช่วงที่เก็บ

ตัวเลขจริงและชื่อ host เก็บไว้เป็นส่วนตัว เพราะคำนวณมาจาก feed

## แนวคิดการออกแบบ

- **ไฟล์ดิบก่อน ฐานข้อมูลทีหลัง** snapshot เป็นไฟล์ข้อความที่เพิ่มอย่างเดียว ไฟล์ DuckDB สร้างใหม่จากไฟล์เหล่านี้ได้เสมอ
- **1 แถวต่อ URL ต่อวัน** แทนการเก็บคอลัมน์ `first_added`/`removed` เพื่อเก็บข้อมูลการเห็นดิบไว้ แล้วคำนวณอายุด้วย SQL
- **feature จาก registrable domain** (ส่วนของโดเมนที่จดทะเบียนได้ เช่น `example.com` จาก `a.b.example.com`) `train.py` ตัดทั้ง host ฟิชชิ่งและ host ปกติให้เหลือส่วนนี้ด้วย `tldextract` (นับ private suffix อย่าง `pages.dev` ด้วย) เพื่อไม่ให้โมเดลโกงจากรูปแบบ subdomain ที่มีแค่ฝั่งเดียว
- **host ปกติไม่มีวันที่** จึงสุ่มแบ่งในทั้งสองแบบ มีแค่ host ฟิชชิ่งที่แบ่งตาม `first_seen`

## แหล่งข้อมูลและเงื่อนไข

- [OpenPhish community feed](https://openphish.com/): ฟรี อัปเดตทุก 12 ชั่วโมง ใช้ได้เพื่อส่วนตัวและงานวิจัย ห้ามใช้เชิงพาณิชย์ ห้ามเผยแพร่ต่อ
- [Tranco list](https://tranco-list.eu/): อันดับเว็บไซต์ยอดนิยมสำหรับงานวิจัย ใช้เป็นตัวอย่าง host ปกติ
