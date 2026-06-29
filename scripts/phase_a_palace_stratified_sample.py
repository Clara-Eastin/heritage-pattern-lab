"""阶段A v4：故宫pilot正式写入20件。完整闭环 + 备份 + 验证。"""

from __future__ import annotations
import argparse, hashlib, json, os, random, shutil, sqlite3, sys, time, uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import requests
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "database" / "heritage_patterns.db"
BACKUP_DIR = ROOT / "database" / "backups"
IMG_DIR = ROOT / "assets" / "crawled" / "故宫博物院" / "analysis"
IMG_DIR.mkdir(parents=True, exist_ok=True)

MUSEUM_ID, MUSEUM_NAME = "M007", "故宫博物院"
API_BASE = "https://digicol.dpm.org.cn"
UA = "heritage-pattern-lab/1.0 (course research)"
SEED = 20260628
ANALYSIS_MAX_PX, IMG_MIN_KB, IMG_MIN_PX = 1600, 15, 200
REQUEST_DELAY = 0.7
MAX_DISCOVERY_API = 180; MAX_SAMPLE_API = 80; MAX_DETAIL_API = 40
MAX_IMAGE_API = 40; MAX_RETRIES = 2; MAX_RUNTIME_MIN = 25
SOFT_LIMITS = {"dynasty": 6, "category": 6, "canonical": 5}
RULE_VERSION = "palace-pilot-v4"

CATEGORY_MAP: dict[str, tuple[str, str]] = {
    "Ceramics":("陶瓷器","陶瓷"),"Jade":("玉石器","玉石"),
    "Bronze, Brass, and Copper":("青铜器","青铜"),
    "Gold and Silver":("金银器","金银"),"Lacquer":("漆器","漆"),
    "Enamels":("珐琅器","珐琅"),"Textiles":("织绣","织绣"),
    "Paintings":("书画","书画"),"Calligraphy":("书画","书法"),
    "Sculpture":("雕塑","雕塑"),"Carvings":("雕刻品","雕刻"),
    "Scholar's Tools":("文具","文具"),
    "Timepieces and Instruments":("钟表仪器","钟表"),
    "Jewelry and Decoration":("珍宝","珍宝"),
    "Religious Artefacts":("宗教物品","宗教"),
    "Arms, Armor and Ceremonial Articles":("武备仪仗","武备"),
    "Imperial Seals and Albums":("玺印符牌","玺印"),
    "Epigraphs and Inscriptions":("铭刻","铭刻"),
    "Historical Documents and Rare Books":("古籍文献","古籍"),
    "Architectural Fragments, Models and Interiors":("建筑部件","建筑"),
    "Articles for Daily Life":("生活用具","生活"),
    "International Items":("外国文物","外国"),
    "Other Artefacts":("其他文物","其他"),"Other Crafts":("其他工艺","其他"),
    "Rubbings":("碑帖","碑帖"),
}
DYNASTY_GROUP: dict[str,str] = {
    "新石器时代":"先秦","夏":"先秦","商":"先秦","周":"先秦","春秋":"先秦","战国":"先秦",
    "秦":"秦汉","汉":"秦汉","三国":"魏晋南北朝","晋":"魏晋南北朝","南北朝":"魏晋南北朝",
    "隋":"隋唐五代","唐":"隋唐五代","五代十国":"隋唐五代",
    "辽":"宋辽金","宋":"宋辽金","金":"宋辽金","元":"元","明":"明","清":"清","近现代":"近代",
}

sys.path.insert(0, str(ROOT))
from src.analysis.motif_text_extractor import extract_motifs_from_text, MotifEvidence
from src.analysis.motif_area_ratio import infer_area_ratio

# ── helpers ──
def now_utc(): return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
def pm_id(u): return f"PM{hashlib.sha1(u.encode()).hexdigest()[:16]}"
def sha256(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def api(s, ep, payload):
    for a in range(MAX_RETRIES+1):
        try:
            r = s.post(f"{API_BASE}{ep}", json=payload, timeout=20); r.raise_for_status()
            return r.json()
        except:
            if a<MAX_RETRIES: time.sleep(1.5*(a+1))
    raise RuntimeError(f"API fail:{ep}")
def fetch_items(s, page, cat_id=None, dyn_id=None):
    p = {"page":page}
    if cat_id: p["cateList"]=[cat_id]
    if dyn_id: p["dynastyList"]=[dyn_id]
    return api(s,"/cultural/queryList",p)

def fetch_detail(s, uid):
    try:
        r=s.get(f"{API_BASE}/cultural/detail?id={uid}",timeout=15); r.raise_for_status(); r.encoding="utf-8"
        from bs4 import BeautifulSoup
        soup=BeautifulSoup(r.text,"html.parser")
        for sel in [".detail-content",".content",".text","main","body"]:
            n=soup.select_one(sel)
            if n:
                t=n.get_text(" ",strip=True)
                if len(t)>20: return t[:1500]
        return soup.get_text(" ",strip=True)[:1000]
    except: return ""

def dl_image(url, out, max_px):
    if out.exists() and out.stat().st_size>=IMG_MIN_KB*1024:
        try:
            with Image.open(out) as im: return True, im.size[0], im.size[1]
        except: pass
    tmp=out.with_suffix(out.suffix + ".tmp")
    try:
        r=requests.get(url,headers={"User-Agent":UA},timeout=40,stream=True); r.raise_for_status()
        with open(tmp,"wb") as f:
            for c in r.iter_content(65536): f.write(c)
        if tmp.stat().st_size<IMG_MIN_KB*1024: os.remove(str(tmp)); return False,0,0
        im=Image.open(tmp); w,h=im.size
        if max(w,h)>max_px:
            ratio=max_px/max(w,h); im=im.resize((int(w*ratio),int(h*ratio)),Image.LANCZOS); w,h=im.size
        im.save(tmp,"JPEG",quality=88); os.replace(str(tmp),str(out)); return True,w,h
    except:
        try:
            if tmp.exists(): os.remove(str(tmp))
        except OSError:
            pass
        return False,0,0

def find_evidence(name, desc, category):
    sources=[]
    if desc and len(desc)>10: sources.append(("description",desc))
    if name: sources.append(("artifact_name",name))
    all_ev=[]
    for sl,t in sources:
        for ev in extract_motifs_from_text(t,sl): all_ev.append(ev)
    best={}
    for ev in all_ev:
        if ev.fine_motif_label not in best or ev.text_confidence>best[ev.fine_motif_label].text_confidence:
            best[ev.fine_motif_label]=ev
    return list(best.values())

def score_cand(item,evidences,dyn_counts,cat_counts,canon_counts):
    d=DYNASTY_GROUP.get(item.get("dynastyName",""),"待考")
    c=CATEGORY_MAP.get(item.get("categoryName",""),("综合器物","综合"))[0]
    s=0.0
    dc=dyn_counts.get(d,0)
    if dc==0: s+=3.0
    elif dc<SOFT_LIMITS["dynasty"]: s+=1.5
    cc=cat_counts.get(c,0)
    if cc==0: s+=3.0
    elif cc<SOFT_LIMITS["category"]: s+=1.5
    for ev in evidences:
        c2=canon_counts.get(ev.canonical_motif_label,0)
        if c2==0: s+=2.0
        elif c2<SOFT_LIMITS["canonical"]: s+=1.0
    return s+0.5*max((ev.text_confidence for ev in evidences),default=0)

# ── main ──
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--dry-run",action="store_true")
    parser.add_argument("--limit",type=int,default=20)
    args=parser.parse_args()
    dry,limit=args.dry_run,args.limit
    t0=time.perf_counter()
    req={"discovery":0,"sample":0,"detail":0,"image":0,"retry":0}

    session=requests.Session()
    session.headers.update({"User-Agent":UA,"Content-Type":"application/json;charset=utf-8"})
    print(f"=== 故宫pilot v4 {'dry-run' if dry else 'FORMAL'} ===")

    # 1. cats/dyns
    cats=api(session,"/categoryList",{})["result"]
    dyns=api(session,"/dynastyList",{})["result"]
    req["discovery"]+=2

    # 2. existing
    conn=sqlite3.connect(str(DB_PATH))
    existing_sids=set(r[0] for r in conn.execute("SELECT source_item_id FROM artifacts WHERE museum_id=? AND artifact_id LIKE 'PM%'",(MUSEUM_ID,)))
    conn.close()

    # 3. discover combos
    combos=[]
    for cat in cats:
        for dyn in dyns:
            if req["discovery"]>=MAX_DISCOVERY_API: break
            try:
                d=fetch_items(session,1,cat["id"],dyn["id"]); req["discovery"]+=1
                rc=d.get("recordcount",0)
                if rc>0: combos.append({"cat_id":cat["id"],"cat_name":cat["name"],"dyn_id":dyn["id"],"dyn_name":dyn["name"],"recordcount":rc,"pagecount":d.get("pagecount",1)})
                time.sleep(0.15)
            except: continue
            if len(combos)%50==0: print(f"  发现{len(combos)}组合 (发现API:{req['discovery']})")
    rng=random.Random(SEED); rng.shuffle(combos)
    print(f"组合:{len(combos)} 发现API:{req['discovery']}")

    # 4. sample
    seen_sids=set(existing_sids)
    candidates=[]; dyn_counts={}; cat_counts={}; canon_counts={}

    for combo in combos:
        if len(candidates)>=limit or req["sample"]>=MAX_SAMPLE_API: break
        pc=max(1,min(combo["pagecount"],3))
        pages=list(range(1,combo["pagecount"]+1)); rng.shuffle(pages)
        for page in pages[:pc]:
            if len(candidates)>=limit or req["sample"]>=MAX_SAMPLE_API: break
            try:
                d=fetch_items(session,page,combo["cat_id"],combo["dyn_id"]); req["sample"]+=1
            except: continue
            rows=d.get("rows",[]); rng.shuffle(rows)
            page_cands=[]
            for item in rows:
                uid=str(item.get("uuid",""))
                if uid in seen_sids: continue
                if str(item.get("hasImage","0"))!="1": continue
                img_url=str(item.get("centerImage","") or "")
                if not img_url: continue
                name=str(item.get("name",""))
                if not name: continue
                desc=""
                if not dry and req["detail"]<MAX_DETAIL_API:
                    desc=fetch_detail(session,uid); req["detail"]+=1; time.sleep(0.3)
                cate=str(item.get("categoryName",""))
                cat,mat=CATEGORY_MAP.get(cate,("综合器物","综合"))
                evs=find_evidence(name,desc,cat)
                if not evs: continue
                aid=pm_id(uid)
                dr=str(item.get("dynastyName",""))
                dg=DYNASTY_GROUP.get(dr,"待考")
                page_cands.append({"uuid":uid,"artifact_id":aid,"name":name,"dyn_raw":dr,"dyn_group":dg,"cat":cat,"mat":mat,"cat_en":cate,"img_url":img_url,"desc":desc,"evidences":evs,"combo":combo,"page":page})
            for c in page_cands:
                c["score"]=score_cand({"dynastyName":c["dyn_raw"],"categoryName":c["cat_en"]},c["evidences"],dyn_counts,cat_counts,canon_counts)
            page_cands.sort(key=lambda x:x["score"],reverse=True)
            for c in page_cands:
                if len(candidates)>=limit: break
                if c["uuid"] in seen_sids: continue
                if dyn_counts.get(c["dyn_group"],0)>=SOFT_LIMITS["dynasty"]: continue
                if cat_counts.get(c["cat"],0)>=SOFT_LIMITS["category"]: continue
                co=False
                for ev in c["evidences"]:
                    if canon_counts.get(ev.canonical_motif_label,0)>=SOFT_LIMITS["canonical"]: co=True; break
                if co: continue
                seen_sids.add(c["uuid"]); candidates.append(c)
                dyn_counts[c["dyn_group"]]=dyn_counts.get(c["dyn_group"],0)+1
                cat_counts[c["cat"]]=cat_counts.get(c["cat"],0)+1
                for ev in c["evidences"]: canon_counts[ev.canonical_motif_label]=canon_counts.get(ev.canonical_motif_label,0)+1
            time.sleep(REQUEST_DELAY)

    selected=candidates[:limit]
    print(f"\n候选:{len(selected)} dyn:{dyn_counts} cat:{cat_counts} canon:{canon_counts}")

    if dry:
        for i,s in enumerate(selected):
            ev=s["evidences"][0] if s["evidences"] else None
            ar_label=""
            if ev: ar=infer_area_ratio(ev.clause_text); ar_label=f"MAR={ar.area_ratio_level}"
            print(f"[{i+1:>2}] {s['name'][:40]} dyn={s['dyn_group']} cat={s['cat']} fine={ev.fine_motif_label if ev else '?'} {ar_label}")
        print(f"\ndry-run完成。API: 发现{req['discovery']}+采样{req['sample']}。未修改DB。")
        return

    # ── FORMAL WRITE ──
    print(f"\n=== 正式写入 {len(selected)} 件 ===")
    BACKUP_DIR.mkdir(exist_ok=True)
    ts=datetime.now().strftime("%Y%m%d_%H%M%S")
    backup=BACKUP_DIR/f"heritage_patterns_before_palace_pilot_{ts}.db"
    shutil.copy2(str(DB_PATH),str(backup))
    print(f"备份:{backup} ({backup.stat().st_size/1024:.0f}KB)")

    conn=sqlite3.connect(str(DB_PATH)); conn.execute("PRAGMA journal_mode=WAL")
    ok_art=0; ok_img=0; ok_ev=0; fail_img=0; fail_total=0
    for si,s in enumerate(selected):
        if ok_art>=limit: break
        print(f"[{si+1:>2}/{len(selected)}] {s['name'][:35]}...",end=" ")
        # dedup
        ex=conn.execute("SELECT 1 FROM artifacts WHERE source_item_id=? AND museum_id=?",(s["uuid"],MUSEUM_ID)).fetchone()
        if ex: print("SKIP(exists)"); continue
        # download
        if req["image"]>=MAX_IMAGE_API: print("SKIP(img_quota)"); fail_total+=1; continue
        ip=IMG_DIR/f"{s['artifact_id']}.jpg"
        ok,w,h=dl_image(s["img_url"],ip,ANALYSIS_MAX_PX); req["image"]+=1
        if not ok: print("FAIL(img)"); fail_img+=1; fail_total+=1; continue
        if w<IMG_MIN_PX or h<IMG_MIN_PX: print(f"FAIL(size {w}x{h})"); fail_total+=1; continue
        ih=sha256(ip)
        # artifacts
        try:
            ra={"artifact_id":s["artifact_id"],"museum_id":MUSEUM_ID,"museum_name":MUSEUM_NAME,"source_item_id":s["uuid"],"artifact_name":s["name"],"source_url":f"https://digicol.dpm.org.cn/cultural/detail?id={s['uuid']}","dynasty_raw":s["dyn_raw"],"dynasty_group":s["dyn_group"],"artifact_category":s["cat"],"material":s["mat"],"collection_number":"","description":s.get("desc","") or f"故宫数字文物库。分类:{s['cat_en']}。","image_url":s["img_url"],"image_path":str(Path("assets/crawled/故宫博物院/analysis")/f"{s['artifact_id']}.jpg"),"copyright_note":"故宫博物院数字文物库公开数据；课程研究展示使用。","crawl_time":now_utc(),"record_source":"palace_api_stratified","data_quality_score":0.75,"region":"华北","museum_focus":"明清宫廷器物与装饰纹样","technique":"","dimensions":"","local_image_path":""}
            ca=list(ra.keys()); conn.execute(f"INSERT INTO artifacts ({','.join(ca)}) VALUES ({','.join('?' for _ in ca)})",[ra[c] for c in ca]); ok_art+=1
            # artifact_images
            iid=f"IMG_{s['artifact_id']}"
            ri={"image_id":iid,"artifact_id":s["artifact_id"],"museum_id":MUSEUM_ID,"museum_name":MUSEUM_NAME,"image_url":s["img_url"],"image_path":str(ip),"local_path":str(ip),"image_role":"原文物图(analysis)","download_status":"downloaded","image_hash":ih,"width":w,"height":h,"copyright_note":"故宫博物院数字文物库","source_url":ra["source_url"],"source_image_url":s["img_url"],"crawl_time":now_utc(),"created_at":now_utc()}
            ci=list(ri.keys()); conn.execute(f"INSERT INTO artifact_images ({','.join(ci)}) VALUES ({','.join('?' for _ in ci)})",[ri[c] for c in ci]); ok_img+=1
            # evidence
            ev_ok=0
            for ev in s["evidences"]:
                ar=infer_area_ratio(ev.clause_text)
                eh=ev.evidence_hash(s["artifact_id"])
                dup=conn.execute("SELECT 1 FROM artifact_motif_evidence WHERE evidence_hash=?",(eh,)).fetchone()
                if dup: continue
                re={"artifact_id":s["artifact_id"],"image_id":iid,"fine_motif_label":ev.fine_motif_label,"canonical_motif_label":ev.canonical_motif_label,"matched_keyword":ev.matched_keyword,"evidence_text":ev.evidence_text,"evidence_start":ev.evidence_start,"evidence_end":ev.evidence_end,"clause_text":ev.clause_text,"clause_start":ev.clause_start,"clause_end":ev.clause_end,"evidence_source":ev.evidence_source,"evidence_level":ev.evidence_level,"evidence_hash":eh,"text_confidence":ev.text_confidence,"visual_confidence":None,"fusion_confidence":None,"area_ratio_min":ar.area_ratio_min,"area_ratio_max":ar.area_ratio_max,"estimated_area_ratio":ar.estimated_area_ratio,"area_ratio_level":ar.area_ratio_level,"area_ratio_method":ar.area_ratio_method,"area_ratio_evidence":ar.area_ratio_evidence,"motif_dominance_score":None,"dominance_level":None,"model_version":None,"rule_version":RULE_VERSION,"created_at":now_utc(),"updated_at":now_utc()}
                ce=list(re.keys()); conn.execute(f"INSERT INTO artifact_motif_evidence ({','.join(ce)}) VALUES ({','.join('?' for _ in ce)})",[re[c] for c in ce]); ok_ev+=1; ev_ok+=1
            conn.commit()
            print(f"OK (+{1}a +{1}i +{ev_ok}e)")
        except Exception as ex:
            conn.execute("ROLLBACK"); fail_total+=1; print(f"FAIL(db:{ex})")

    conn.close()
    elapsed=time.perf_counter()-t0
    print(f"\n=== 结果 ===")
    print(f"artifacts新增:{ok_art} artifact_images新增:{ok_img} evidence新增:{ok_ev}")
    print(f"图片失败:{fail_img} 总计失败:{fail_total}")
    print(f"朝代:{dyn_counts} 器物:{cat_counts} canon纹样:{canon_counts}")
    desc_fetched=sum(1 for s in selected[:ok_art] if s.get("desc",""))
    mar_avail=0
    for s in selected[:ok_art]:
        for ev in s["evidences"]:
            if infer_area_ratio(ev.clause_text).area_ratio_method=="text_explicit": mar_avail+=1; break
    print(f"描述获取:{desc_fetched} MAR可用:{mar_avail}")
    total_req=req["discovery"]+req["sample"]+req["detail"]+req["image"]
    print(f"API: 发现{req['discovery']}+采样{req['sample']}+详情{req['detail']}+图片{req['image']} = {total_req}")
    print(f"耗时:{elapsed:.0f}s 备份:{backup}")

    # verify
    print("\n=== 验证 ===")
    c2=sqlite3.connect(str(DB_PATH))
    ic=c2.execute("PRAGMA integrity_check").fetchone()[0]; print(f"integrity:{ic}")
    fk=len(c2.execute("PRAGMA foreign_key_check").fetchall()); print(f"fk_violations:{fk}")
    null_aid=c2.execute("SELECT COUNT(*) FROM artifacts WHERE artifact_id IS NULL OR TRIM(artifact_id)=''").fetchone()[0]; print(f"空artifact_id:{null_aid}")
    null_iid=c2.execute("SELECT COUNT(*) FROM artifact_images WHERE image_id IS NULL OR TRIM(image_id)=''").fetchone()[0]; print(f"空image_id:{null_iid}")
    orphan_img=c2.execute("SELECT COUNT(*) FROM artifact_images i LEFT JOIN artifacts a ON i.artifact_id=a.artifact_id WHERE a.artifact_id IS NULL").fetchone()[0]; print(f"孤立图片:{orphan_img}")
    orphan_ev=c2.execute("SELECT COUNT(*) FROM artifact_motif_evidence e LEFT JOIN artifacts a ON e.artifact_id=a.artifact_id WHERE a.artifact_id IS NULL").fetchone()[0]; print(f"孤立证据:{orphan_ev}")
    pm_img=c2.execute("SELECT image_path FROM artifact_images WHERE museum_id=? AND image_path LIKE '%PM%'",(MUSEUM_ID,)).fetchall()
    readable=0
    for (p,) in pm_img:
        pp=Path(p);
        if not pp.is_absolute(): pp=ROOT/p
        if pp.exists():
            try:
                with Image.open(pp) as im: im.verify(); readable+=1
            except: pass
    print(f"图片可读:{readable}/{len(pm_img)}")
    c2.close()
    print(f"\n故宫pilot正式写入完成：{ok_art}件。可运行Streamlit验收。")


if __name__=="__main__": main()
