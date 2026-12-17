#!/usr/bin/env python3
"""سحب فصول رواية من موقع وترجمتها للعربية - يشتغل على Termux.

أمثلة:
  python novel_dl.py "https://site.com/novel/xyz" --mode toc --count 50
  python novel_dl.py "https://site.com/novel/xyz/chapter-1" --mode next --count 100
"""
import argparse, os, re, sys, time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from deep_translator import GoogleTranslator

HEADERS = {"User-Agent": "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 "
                         "Chrome/120 Mobile Safari/537.36"}
CHUNK = 4500  # حد الترجمة لكل طلب


def fetch(url, tries=4):
    for i in range(tries):
        try:
            r = requests.get(url, headers=HEADERS, timeout=25)
            r.raise_for_status()
            return r.text
        except Exception:
            time.sleep(2 * (i + 1))
    raise RuntimeError(f"فشل التحميل: {url}")


def chapter_links(toc_url):
    soup = BeautifulSoup(fetch(toc_url), "html.parser")
    host = urlparse(toc_url).netloc
    pat = re.compile(r"chapter|chap|/ch[-_]?\d|capitulo|/\d+/?$", re.I)
    seen, out = set(), []
    for a in soup.find_all("a", href=True):
        u = urljoin(toc_url, a["href"]).split("#")[0]
        if urlparse(u).netloc == host and pat.search(u) and u not in seen:
            seen.add(u)
            out.append(u)
    return out


def extract(html):
    """يختار العنصر اللي فيه أكبر نص فقرات، ويرجع (العنوان، النص)."""
    soup = BeautifulSoup(html, "html.parser")
    for t in soup(["script", "style", "nav", "header", "footer", "aside", "form"]):
        t.decompose()
    best, best_len = None, 0
    for el in soup.find_all(["div", "article", "section"]):
        ps = el.find_all("p", recursive=False) or el.find_all("p")
        n = sum(len(p.get_text(strip=True)) for p in ps)
        if n > best_len:
            best, best_len = el, n
    if best is None:
        return "", ""
    paras = [p.get_text(" ", strip=True) for p in best.find_all("p")]
    paras = [p for p in paras if p]
    h = soup.find(["h1", "h2"])
    return (h.get_text(strip=True) if h else ""), "\n".join(paras)


def next_link(html, base):
    soup = BeautifulSoup(html, "html.parser")
    a = soup.find("a", rel=lambda r: r and "next" in r) or soup.find(
        "a", string=re.compile(r"next|التالي|siguiente", re.I))
    return urljoin(base, a["href"]) if a and a.get("href") else None


def translate(text, target="ar"):
    tr = GoogleTranslator(source="auto", target=target)
    chunks, cur = [], ""
    for line in text.split("\n"):
        if len(cur) + len(line) + 1 > CHUNK and cur:
            chunks.append(cur)
            cur = ""
        cur += line + "\n"
    if cur.strip():
        chunks.append(cur)
    out = []
    for c in chunks:
        for i in range(4):
            try:
                out.append(tr.translate(c.strip()))
                break
            except Exception:
                time.sleep(2 * (i + 1))
        else:
            out.append(c)  # لو فشلت الترجمة نبقي الأصل
    return "\n".join(out)


def process(idx, url, outdir, target):
    path = os.path.join(outdir, f"{idx:04d}.txt")
    if os.path.exists(path):  # استكمال: تخطي الموجود
        return idx, "موجود"
    title, body = extract(fetch(url))
    if len(body) < 200:
        return idx, "نص قصير/فارغ"
    ar_title = translate(title, target) if title else f"الفصل {idx}"
    ar_body = translate(body, target)
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"{ar_title}\n\n{ar_body}\n")
    return idx, "تم"


def merge(outdir, name):
    files = sorted(f for f in os.listdir(outdir) if re.fullmatch(r"\d{4}\.txt", f))
    with open(os.path.join(outdir, name), "w", encoding="utf-8") as out:
        for f in files:
            out.write(open(os.path.join(outdir, f), encoding="utf-8").read())
            out.write("\n" + "=" * 30 + "\n\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--mode", choices=["toc", "next"], default="toc",
                    help="toc: صفحة فهرس الفصول | next: ابدأ من فصل وتابع الزر التالي")
    ap.add_argument("--start", type=int, default=1, help="رقم أول فصل")
    ap.add_argument("--count", type=int, default=20)
    ap.add_argument("--out", default="novel_ar")
    ap.add_argument("--lang", default="ar")
    ap.add_argument("--workers", type=int, default=0, help="0 = تلقائي حسب الجهاز")
    a = ap.parse_args()

    os.makedirs(a.out, exist_ok=True)
    workers = a.workers or min((os.cpu_count() or 2) * 2, 8)
    print(f"عدد المعالجات المتوازية: {workers}")

    if a.mode == "toc":
        links = chapter_links(a.url)[a.start - 1: a.start - 1 + a.count]
        print(f"لقيت {len(links)} فصل")
        jobs = list(enumerate(links, a.start))
    else:  # next: نتتبع الروابط تسلسلياً ثم نترجم بالتوازي
        jobs, url = [], a.url
        for i in range(a.start, a.start + a.count):
            jobs.append((i, url))
            try:
                url = next_link(fetch(url), url)
            except Exception:
                url = None
            if not url:
                break

    with ThreadPoolExecutor(workers) as ex:
        futs = [ex.submit(process, i, u, a.out, a.lang) for i, u in jobs]
        for f in futs:
            try:
                i, st = f.result()
                print(f"فصل {i}: {st}")
            except Exception as e:
                print("خطأ:", e)

    merge(a.out, "all.txt")
    print(f"انتهى. الملفات في: {a.out}/ (الملف المدمج all.txt)")


if __name__ == "__main__":
    sys.exit(main())
