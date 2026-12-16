"""Step 5: classifier (phishing vs benign) บน host + วัด drift

อ่าน phishing hosts จาก phishwatch.duckdb (รัน build_db.py ก่อน)
อ่าน benign hosts จาก benign_hosts.txt (รัน make_benign.py ก่อน)

เทียบ 2 วิธีแบ่งข้อมูล:
  random : สุ่มปนทุกวัน (baseline)
  time   : เทรนวันเก่า ทดสอบวันใหม่ (วัด drift จริง)
ส่วนที่ต่างกันของสองคะแนนคือขนาด drift (+ ผลของ temporal leakage ในแบบสุ่ม)
"""
from pathlib import Path

import duckdb
import pandas as pd
import tldextract
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, f1_score
from sklearn.model_selection import train_test_split

from features import host_features

FEATURE_NAMES = list(host_features("a"))

SEED = 42
STRIP_SUBDOMAIN = True  # ตัด subdomain เหลือ registrable domain ทั้งสองฝั่ง (กัน leakage จาก Tranco)

# ใช้ public suffix list ที่ติดมากับแพ็กเกจ (ไม่โหลดเน็ต) รวมส่วน private
# ทำให้ x.pages.dev / x.blogspot.com ยังเป็นชื่อเต็ม เพราะเจ้าของ x คือตัวตนจริงของไซต์
_extract = tldextract.TLDExtract(suffix_list_urls=(), include_psl_private_domains=True)


def registrable(host):
    return _extract(host).top_domain_under_public_suffix or host
TEST_FRACTION = 0.25


def load_phishing():
    con = duckdb.connect("phishwatch.duckdb", read_only=True)
    df = con.execute(
        """
        SELECT host, MIN(fetched_date) AS first_seen
        FROM urls
        WHERE host IS NOT NULL AND host <> ''
        GROUP BY host
        """
    ).df()
    con.close()
    df["first_seen"] = pd.to_datetime(df["first_seen"])
    return df


def load_benign():
    lines = Path("benign_hosts.txt").read_text(encoding="utf-8").splitlines()
    return [h.strip().lower() for h in lines if h.strip()]


def featurize(hosts):
    return pd.DataFrame([host_features(h) for h in hosts], columns=FEATURE_NAMES)


def fit_eval(X_tr, y_tr, X_te, y_te, cols):
    model = RandomForestClassifier(n_estimators=200, random_state=SEED, n_jobs=-1)
    model.fit(X_tr[cols], y_tr)
    pred = model.predict(X_te[cols])
    return accuracy_score(y_te, pred), f1_score(y_te, pred), model


def main():
    phish = load_phishing()
    benign = load_benign()
    if STRIP_SUBDOMAIN:
        phish["host"] = phish["host"].map(registrable)
        # host ซ้ำหลังตัด subdomain: เก็บวันแรกสุด
        phish = phish.groupby("host", as_index=False)["first_seen"].min()
        benign = sorted({registrable(h) for h in benign})
    days = sorted(phish["first_seen"].dt.date.unique())
    print(f"phishing hosts (distinct): {len(phish)} | benign hosts: {len(benign)}")
    print(f"first_seen days: {days[0]} .. {days[-1]} ({len(days)} วัน)")

    # ใช้ first_seen เป็นวันของ host (host เดียวกันนับครั้งเดียว กันซ้ำข้ามวัน)
    ph = pd.DataFrame({"host": phish["host"], "y": 1, "day": phish["first_seen"]})
    be = pd.DataFrame({"host": benign, "y": 0, "day": pd.NaT})
    X_ph, X_be = featurize(ph["host"]), featurize(be["host"])
    ph = pd.concat([ph, X_ph], axis=1)
    be = pd.concat([be, X_be], axis=1)

    # ---- 1) random split (baseline) ----
    all_df = pd.concat([ph, be], ignore_index=True)
    tr, te = train_test_split(
        all_df, test_size=TEST_FRACTION, stratify=all_df["y"], random_state=SEED
    )
    acc_r, f1_r, _ = fit_eval(tr, tr["y"], te, te["y"], FEATURE_NAMES)
    print(f"\n[random split] acc={acc_r:.3f} f1={f1_r:.3f} (train {len(tr)}, test {len(te)})")

    # ---- 2) time split ----
    if len(days) < 2:
        print("\n[time split] ข้าม: มี first_seen แค่ 1 วัน รอข้อมูลสะสม")
        return
    # ให้ test ≈ 25% ของ phishing: เลือกวันล่าสุดย้อนขึ้นไปจนถึงสัดส่วนที่ต้องการ
    counts = ph.groupby(ph["day"].dt.date).size()
    cutoff, acc_n = days[-1], 0
    for d in reversed(days):
        acc_n += counts[d]
        cutoff = d
        if acc_n >= TEST_FRACTION * len(ph):
            break
    if cutoff == days[0]:
        cutoff = days[1]
    ph_tr = ph[ph["day"].dt.date < cutoff]
    ph_te = ph[ph["day"].dt.date >= cutoff]
    be_tr, be_te = train_test_split(be, test_size=TEST_FRACTION, random_state=SEED)
    tr_t = pd.concat([ph_tr, be_tr], ignore_index=True)
    te_t = pd.concat([ph_te, be_te], ignore_index=True)
    acc_t, f1_t, model = fit_eval(tr_t, tr_t["y"], te_t, te_t["y"], FEATURE_NAMES)
    print(
        f"[time split]   acc={acc_t:.3f} f1={f1_t:.3f} "
        f"(train < {cutoff}: phishing {len(ph_tr)}; test >= {cutoff}: phishing {len(ph_te)})"
    )
    print(f"drift (acc ลดลง) = {acc_r - acc_t:+.3f} | (f1 ลดลง) = {f1_r - f1_t:+.3f}")
    print("หมายเหตุ: benign (Tranco) ไม่มีวันที่ จึงสุ่มแบ่งในทั้งสองแบบ")

    # ---- 3) feature importance + ablation (เช็ก leakage จาก subdomain) ----
    print("\nfeature importance (time split):")
    for name, imp in sorted(zip(FEATURE_NAMES, model.feature_importances_), key=lambda x: -x[1]):
        print(f"  {name:12s} {imp:.3f}")
    print("\nablation (ตัดทีละ feature, time split):")
    for drop in FEATURE_NAMES:
        cols = [c for c in FEATURE_NAMES if c != drop]
        a, f, _ = fit_eval(tr_t, tr_t["y"], te_t, te_t["y"], cols)
        print(f"  ไม่มี {drop:12s} acc={a:.3f} f1={f:.3f}")


if __name__ == "__main__":
    main()
