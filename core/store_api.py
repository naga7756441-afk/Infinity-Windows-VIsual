"""Данные для W1X Store: приложения с GitHub (репозитории, Social preview, README, релизы, загрузки)."""
import json
import os
import re
import time
import urllib.error
import urllib.request

from .config import APP_DIR

OWNER = "naga7756441-afk"
AUTHOR = "W1CKIX"
CACHE = os.path.join(APP_DIR, "store")
UA = {"User-Agent": "W1X-Store (Infinity Windows Visual)"}


class RateLimited(Exception):
    pass


def _get(url, accept=None, timeout=15):
    headers = dict(UA)
    if accept:
        headers["Accept"] = accept
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as ex:
        if ex.code in (403, 429):
            raise RateLimited() from ex
        raise


def _cached(name, ttl, loader):
    """Берёт из кэша, если он свежий; если GitHub ограничил запросы — отдаёт даже старый кэш."""
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, name)
    if os.path.exists(path) and time.time() - os.path.getmtime(path) < ttl:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    try:
        data = loader()
    except (RateLimited, urllib.error.URLError, OSError):
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        raise
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    return data


def list_apps(force=False):
    def load():
        raw = json.loads(_get(f"https://api.github.com/users/{OWNER}/repos?per_page=100&sort=updated"))
        apps = []
        for r in raw:
            if r.get("fork") or r.get("archived"):
                continue
            apps.append({
                "name": r["name"], "title": r["name"].replace("-", " ").strip(),
                "description": r.get("description") or "", "language": r.get("language") or "",
                "stars": r.get("stargazers_count", 0), "updated": r.get("pushed_at") or r.get("updated_at") or "",
                "branch": r.get("default_branch") or "main", "url": r.get("html_url"),
                "license": (r.get("license") or {}).get("name", ""), "size_kb": r.get("size", 0),
                "topics": r.get("topics") or [],
            })
        return apps
    if force:
        try:
            os.remove(os.path.join(CACHE, "apps.json"))
        except OSError:
            pass
    return _cached("apps.json", 600, load)


def social_image(app):
    """Путь к картинке Social preview (как в превью ссылки на GitHub). Кэш — 1 день."""
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, f"{app}.img")
    if os.path.exists(path) and time.time() - os.path.getmtime(path) < 86400:
        return path
    try:
        html = _get(f"https://github.com/{OWNER}/{app}").decode("utf-8", "ignore")
        m = re.search(r'<meta\s+property="og:image"\s+content="([^"]+)"', html)
        url = m.group(1) if m else f"https://opengraph.githubassets.com/1/{OWNER}/{app}"
        data = _get(url.replace("&amp;", "&"))
        with open(path, "wb") as f:
            f.write(data)
    except Exception:
        if not os.path.exists(path):
            return None
    return path


def readme(app):
    def load():
        try:
            return {"text": _get(f"https://api.github.com/repos/{OWNER}/{app}/readme",
                                 accept="application/vnd.github.raw").decode("utf-8", "ignore")}
        except urllib.error.HTTPError as ex:
            if ex.code == 404:
                return {"text": ""}
            raise
    return _cached(f"{app}.readme.json", 600, load)["text"]


def releases(app):
    def load():
        raw = json.loads(_get(f"https://api.github.com/repos/{OWNER}/{app}/releases?per_page=30"))
        out = []
        for r in raw:
            if r.get("draft"):
                continue
            out.append({
                "tag": r.get("tag_name", ""), "name": r.get("name") or r.get("tag_name", ""),
                "date": (r.get("published_at") or "")[:10], "notes": r.get("body") or "",
                "prerelease": r.get("prerelease", False),
                "assets": [{"name": a["name"], "url": a["browser_download_url"], "size": a.get("size", 0),
                            "downloads": a.get("download_count", 0)} for a in r.get("assets", [])],
                "zip": r.get("zipball_url"),
            })
        return out
    return _cached(f"{app}.releases.json", 600, load)


def best_asset(release):
    """Лучший файл для кнопки «Скачать»: сначала .exe, потом .msi, .zip, иначе первый."""
    assets = release.get("assets") or []
    for ext in (".exe", ".msi", ".zip", ".7z"):
        for a in assets:
            if a["name"].lower().endswith(ext):
                return a
    return assets[0] if assets else None


def source_zip(app, branch):
    return {"name": f"{app}-{branch}.zip", "url": f"https://github.com/{OWNER}/{app}/archive/refs/heads/{branch}.zip",
            "size": 0}


def downloads_dir():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            base = os.path.expandvars(winreg.QueryValueEx(k, "{374DE290-123F-4565-9164-39C4925E467B}")[0])
    except Exception:
        base = os.path.join(os.path.expanduser("~"), "Downloads")
    d = os.path.join(base, "W1X Store")
    os.makedirs(d, exist_ok=True)
    return d


def download(url, name, progress=None, cancelled=lambda: False):
    """Скачивает файл в Загрузки\\W1X Store. progress(получено, всего). Возвращает путь."""
    dest = os.path.join(downloads_dir(), name)
    base, ext = os.path.splitext(dest)
    n = 2
    while os.path.exists(dest):
        dest = f"{base} ({n}){ext}"
        n += 1
    req = urllib.request.Request(url, headers=UA)
    tmp = dest + ".part"
    try:
        _download_to(req, tmp, progress, cancelled)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    os.replace(tmp, dest)
    return dest


def _download_to(req, tmp, progress, cancelled):
    with urllib.request.urlopen(req, timeout=30) as r, open(tmp, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        got = 0
        while True:
            if cancelled():
                raise InterruptedError()
            chunk = r.read(256 * 1024)
            if not chunk:
                break
            f.write(chunk)
            got += len(chunk)
            if progress:
                progress(got, total)
