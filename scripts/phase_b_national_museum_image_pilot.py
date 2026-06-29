"""国博20件正式pilot — 列表页图片采集闭环。
每件文物同时写入 artifacts + artifact_images + artifact_motif_evidence。
"""

from __future__ import annotations
import argparse, hashlib, json, os, random, shutil, sqlite3, sys, time, uuid, re
from datetime import datetime, timezone
from pathlib import Path
from io import BytesIO
import requests
from PIL import Image
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "database" / "heritage_patterns.db"
IMG_DIR = ROOT / "assets" / "crawled" / "中国国家博物馆"
IMG_DIR.mkdir(parents=True, exist_ok=True)
BACKUP_DIR = ROOT / "database" / "backups"

MUSEUM_ID, MUSEUM_NAME = "M003", "中国国家博物馆"
UA = "heritage-pattern-lab/1.0 course research"
SEED = 20260628
REQUEST_DELAY = 0.8
ANALYSIS_MAX_PX = 1600
IMG_MIN_KB, IMG_MIN_PX = 15, 200
MAX_PAGES, MAX_ITEMS = 6, 20
RULE_VERSION = "national-museum-pilot-v1"

DYNASTY_PATTERNS = [
    ("新石器时代|仰韶|龙山|良渚|河姆渡|红山", "先秦"),
    ("夏|商|殷|西周|东周|春秋|战国|先秦", "先秦"),
    ("秦|始皇|汉|西汉|东汉|马王堆", "秦汉"),
    ("三国|魏晋|南北朝|北魏|北齐", "魏晋南北朝"),
    ("隋|唐|五代|十国", "隋唐五代"),
    ("宋|辽|金|北宋|南宋", "宋辽金"),
    ("元", "元"), ("明|洪武|永乐|宣德|成化|嘉靖|万历", "明"),
    ("清|康熙|雍正|乾隆|嘉庆|光绪", "清"),
]

MATERIAL_PATTERNS = [
    ("青铜|铜鼎|铜尊|铜壶|铜簋|铜盘|铜器", "青铜器"),
    ("陶瓷|瓷盘|瓷碗|瓷瓶|瓷罐|陶鼎|陶俑|釉|窑|三彩|青花", "陶瓷器"),
    ("玉琮|玉璧|玉龙|玉佩|玉器|玉饰", "玉石器"),
    ("帛画|帛书|丝|锦|绣|织|服饰", "织绣"),
    ("漆器|漆盘|漆耳杯|漆盒|漆", "漆器"),
    ("金器|银器|金碗|银盘|金银", "金银器"),
    ("石雕|石刻|石屏|画像石|石碑|石", "石刻"),
    ("书画|绘画|立轴|手卷|书法|碑帖|画", "书画"),
    ("甲骨|简牍|木牍|竹简", "文献"),
]

sys.path.insert(0, str(ROOT))
from src.analysis.motif_text_extractor import extract_motifs_from_text
from src.analysis.motif_area_ratio import infer_area_ratio


def now_utc(): return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
def nm_id(sid): return f"NM{hashlib.sha1(sid.encode()).hexdigest()[:16]}"
def sha256(p): return hashlib.sha256(p.read_bytes()).hexdigest()


def fetch_page(session, page):
    if page == 1:
        url = "https://www.chnmuseum.cn/zp/zpml/kgfjp/index.shtml"
    else:
        url = f"https://www.chnmuseum.cn/zp/zpml/kgfjp/index_{page}.shtml"
    r = session.get(url, timeout=20)
    r.raise_for_status()
    r.encoding = "utf-8"
    return r.text


def parse_listing(html):
    """从列表页提取文物名+图片+详情链接三合一。"""
    soup = BeautifulSoup(html, "html.parser")
    all_a = soup.find_all("a", href=re.compile(r"\./202\d+/t\d+_\d+\.shtml"))
    pairs = []
    for i in range(0, len(all_a) - 1, 2):
        img_a = all_a[i]
        name_a = all_a[i + 1]
        imgs = img_a.find_all("img")
        if not imgs:
            continue
        img_src = imgs[0].get("src", "")
        detail_href = name_a.get("href", "").lstrip("./")
        name = name_a.get_text(strip=True)
        if not name or not img_src:
            continue
        sid = "/".join(detail_href.split("/")[-2:])
        full_img_url = "https://www.chnmuseum.cn/zp/zpml/kgfjp/" + img_src.lstrip("./")
        full_detail_url = "https://www.chnmuseum.cn/zp/zpml/kgfjp/" + detail_href
        pairs.append({"name": name, "sid": sid, "detail_url": full_detail_url, "img_url": full_img_url})
    return pairs


def download_image(url, out_path, max_px):
    if out_path.exists() and out_path.stat().st_size >= IMG_MIN_KB * 1024:
        try:
            with Image.open(out_path) as im:
                return True, im.size[0], im.size[1]
        except:
            pass
    tmp = out_path.with_suffix(out_path.suffix + ".tmp")
    try:
        r = requests.get(url, headers={"User-Agent": UA}, timeout=40, stream=True)
        r.raise_for_status()
        with open(tmp, "wb") as f:
            for c in r.iter_content(65536):
                f.write(c)
        if tmp.stat().st_size < IMG_MIN_KB * 1024:
            os.remove(str(tmp))
            return False, 0, 0
        im = Image.open(tmp)
        w, h = im.size
        if max(w, h) > max_px:
            ratio = max_px / max(w, h)
            im = im.resize((int(w * ratio), int(h * ratio)), Image.LANCZOS)
            w, h = im.size
        im.save(tmp, "JPEG", quality=88)
        os.replace(str(tmp), str(out_path))
        return True, w, h
    except:
        try:
            if tmp.exists():
                os.remove(str(tmp))
        except OSError:
            pass
        return False, 0, 0


def infer_dynasty(name, desc=""):
    text = f"{name} {desc}"
    for pat, group in DYNASTY_PATTERNS:
        if re.search(pat, text):
            return re.search(pat, text).group(0)[:20], group
    return "", "待考"


def infer_category(name):
    for pat, cat in MATERIAL_PATTERNS:
        if re.search(pat, name):
            return cat, cat.replace("器", "")
    return "综合器物", "综合"


def has_motif_keyword(name):
    """名称中是否包含纹样关键词。"""
    kw = ["纹", "龙", "凤", "兽面", "云雷", "莲", "花", "鸟", "几何", "弦纹",
          "饕餮", "夔", "蟠螭", "缠枝", "卷草", "海水", "山水", "人物", "铭文", "吉祥"]
    return any(k in name for k in kw)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=MAX_ITEMS)
    args = parser.parse_args()
    limit = args.limit

    # Backup
    BACKUP_DIR.mkdir(exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = BACKUP_DIR / f"heritage_patterns_before_nm_pilot_{ts}.db"
    shutil.copy2(str(DB_PATH), str(backup))
    print(f"备份: {backup} ({backup.stat().st_size / 1024:.0f}KB)")

    session = requests.Session()
    session.headers.update({"User-Agent": UA})

    # 1. Discover + filter by motif keyword. Match with existing NM records lacking images.
    # Load existing NM records that need images
    conn = sqlite3.connect(str(DB_PATH))
    nm_no_img = {}
    for row in conn.execute(
        "SELECT artifact_id, source_item_id, artifact_name FROM artifacts "
        "WHERE museum_id=? AND artifact_id LIKE 'NM%' AND (image_path IS NULL OR image_path='')",
        (MUSEUM_ID,),
    ):
        nm_no_img[row[1]] = {"artifact_id": row[0], "artifact_name": row[2]}
    conn.close()
    print(f"NM缺图记录: {len(nm_no_img)}")

    candidates = []
    for page in range(1, min(MAX_PAGES, 55)):
        try:
            html = fetch_page(session, page)
            pairs = parse_listing(html)
            for p in pairs:
                # Match to existing NM record that needs image
                if p["sid"] not in nm_no_img:
                    continue
                if not has_motif_keyword(p["name"]):
                    continue
                # Add existing artifact_id for UPDATE
                p["artifact_id"] = nm_no_img[p["sid"]]["artifact_id"]
                candidates.append(p)
            print(f"  第{page}页: {len(pairs)}文物, 候选累计{len(candidates)}")
        except Exception as e:
            print(f"  第{page}页: {e}")
        if len(candidates) >= limit * 2:
            break
        time.sleep(REQUEST_DELAY)

    # Priority: explicit motif words first
    explicit_kw = ["纹", "龙纹", "凤纹", "兽面纹", "云雷纹", "缠枝纹", "莲纹"]
    candidates.sort(key=lambda x: sum(1 for k in explicit_kw if k in x["name"]), reverse=True)
    selected = candidates[:limit]
    print(f"\n候选{len(candidates)} → 选取{len(selected)}")

    # 2. Process
    conn = sqlite3.connect(str(DB_PATH))
    conn.execute("PRAGMA journal_mode=WAL")
    ok_art = ok_img = ok_ev = fail_img = 0

    for si, p in enumerate(selected):
        if ok_art >= limit:
            break
        aid = nm_id(p["sid"])
        print(f"[{si + 1:>2}] {p['name'][:35]}...", end=" ")

        # Download image
        ip = IMG_DIR / f"{aid}.jpg"
        ok, w, h = download_image(p["img_url"], ip, ANALYSIS_MAX_PX)
        if not ok:
            print("FAIL(img)")
            fail_img += 1
            continue
        if w < IMG_MIN_PX or h < IMG_MIN_PX:
            print(f"FAIL(size {w}x{h})")
            fail_img += 1
            continue

        ih = hashlib.sha256(ip.read_bytes()).hexdigest()
        dr, dg = infer_dynasty(p["name"])
        cat, mat = infer_category(p["name"])

        # UPDATE existing artifact with image
        try:
            img_rel_path = str(Path("assets/crawled/中国国家博物馆") / f"{aid}.jpg")
            conn.execute(
                "UPDATE artifacts SET image_url=?, image_path=?, local_image_path=?, "
                "crawl_time=? WHERE artifact_id=?",
                (p["img_url"], img_rel_path, img_rel_path, now_utc(), aid),
            )
            ok_art += 1

            # artifact_images
            iid = f"IMG_{aid}"
            ri = {"image_id": iid, "artifact_id": aid, "museum_id": MUSEUM_ID,
                  "museum_name": MUSEUM_NAME, "image_url": p["img_url"],
                  "image_path": str(ip), "local_path": str(ip),
                  "image_role": "原文物图(listing)", "download_status": "downloaded",
                  "image_hash": ih, "width": w, "height": h,
                  "copyright_note": "中国国家博物馆官方网站",
                  "source_url": p["detail_url"], "source_image_url": p["img_url"],
                  "crawl_time": now_utc(), "created_at": now_utc()}
            ci = list(ri.keys())
            conn.execute(f"INSERT INTO artifact_images ({','.join(ci)}) VALUES ({','.join('?' for _ in ci)})",
                         [ri[c] for c in ci])
            ok_img += 1

            # evidence from name
            evs = extract_motifs_from_text(p["name"], "artifact_name")
            ev_ok = 0
            for ev in evs:
                ar = infer_area_ratio(ev.clause_text)
                eh = ev.evidence_hash(p["sid"])
                dup = conn.execute("SELECT 1 FROM artifact_motif_evidence WHERE evidence_hash=?", (eh,)).fetchone()
                if dup:
                    continue
                re_d = {"artifact_id": aid, "image_id": iid, "fine_motif_label": ev.fine_motif_label,
                        "canonical_motif_label": ev.canonical_motif_label, "matched_keyword": ev.matched_keyword,
                        "evidence_text": ev.evidence_text, "evidence_start": ev.evidence_start,
                        "evidence_end": ev.evidence_end, "clause_text": ev.clause_text,
                        "clause_start": ev.clause_start, "clause_end": ev.clause_end,
                        "evidence_source": ev.evidence_source, "evidence_level": ev.evidence_level,
                        "evidence_hash": eh, "text_confidence": ev.text_confidence,
                        "visual_confidence": None, "fusion_confidence": None,
                        "area_ratio_min": ar.area_ratio_min, "area_ratio_max": ar.area_ratio_max,
                        "estimated_area_ratio": ar.estimated_area_ratio,
                        "area_ratio_level": ar.area_ratio_level,
                        "area_ratio_method": ar.area_ratio_method,
                        "area_ratio_evidence": ar.area_ratio_evidence,
                        "motif_dominance_score": None, "dominance_level": None,
                        "model_version": None, "rule_version": RULE_VERSION,
                        "created_at": now_utc(), "updated_at": now_utc()}
                ce = list(re_d.keys())
                conn.execute(f"INSERT INTO artifact_motif_evidence ({','.join(ce)}) VALUES ({','.join('?' for _ in ce)})",
                             [re_d[c] for c in ce])
                ok_ev += 1
                ev_ok += 1
            conn.commit()
            print(f"OK (+1a +1i +{ev_ok}e) {w}x{h}")
        except Exception as ex:
            try:
                conn.execute("ROLLBACK")
            except:
                pass
            print(f"FAIL(db:{ex})")

    conn.close()

    # Verify
    c2 = sqlite3.connect(str(DB_PATH))
    ic = c2.execute("PRAGMA integrity_check").fetchone()[0]
    fk = len(c2.execute("PRAGMA foreign_key_check").fetchall())
    null_aid = c2.execute("SELECT COUNT(*) FROM artifacts WHERE artifact_id IS NULL OR TRIM(artifact_id)=''").fetchone()[0]
    orphan = c2.execute("""SELECT COUNT(*) FROM artifact_images i LEFT JOIN artifacts a ON i.artifact_id=a.artifact_id WHERE a.artifact_id IS NULL""").fetchone()[0]
    nm_total = c2.execute(f"SELECT COUNT(*) FROM artifacts WHERE museum_id='{MUSEUM_ID}' AND artifact_id LIKE 'NM%' AND image_path!=''").fetchone()[0]
    nm_img = c2.execute(f"SELECT COUNT(DISTINCT i.artifact_id) FROM artifact_images i JOIN artifacts a ON i.artifact_id=a.artifact_id WHERE a.museum_id='{MUSEUM_ID}' AND a.artifact_id LIKE 'NM%'").fetchone()[0]
    c2.close()

    print(f"\n=== 结果 ===")
    print(f"新增: art={ok_art} img={ok_img} ev={ok_ev} 图片失败={fail_img}")
    print(f"NM有图: {nm_total} NM图片记录: {nm_img}")
    print(f"integrity={ic} fk={fk} 空ID={null_aid} 孤立={orphan}")
    print(f"备份: {backup}")


if __name__ == "__main__":
    main()
