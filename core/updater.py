"""Проверка обновлений на GitHub (репозиторий из core/version.py).

Как выпустить обновление:
  1) поменяй VERSION в core/version.py и в version.txt (например 1.3.1);
  2) загрузи файлы на GitHub;
  3) (лучше) создай Release с тегом v1.3.1 и прикрепи собранный .exe.
Программа сначала смотрит последний Release, а если релизов нет — файл version.txt в ветке main."""
import json
import urllib.error
import urllib.request

from PySide6.QtCore import QThread, Signal

from .version import REPO, VERSION

UA = {"User-Agent": "Infinity-Windows-Visual", "Accept": "application/vnd.github+json"}


def _get(url, timeout=8):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "ignore")


def parse_version(v):
    v = (v or "").strip().lstrip("vV")
    out = []
    for part in v.split("."):
        num = "".join(ch for ch in part if ch.isdigit())
        out.append(int(num) if num else 0)
    return tuple(out + [0] * (3 - len(out)))


def is_newer(remote, local=VERSION):
    return parse_version(remote) > parse_version(local)


def check():
    """{'version', 'url', 'notes', 'download'} или исключение."""
    page = f"https://github.com/{REPO}"
    try:
        rel = json.loads(_get(f"https://api.github.com/repos/{REPO}/releases/latest"))
        exe = next((a["browser_download_url"] for a in rel.get("assets", [])
                    if a.get("name", "").lower().endswith((".exe", ".zip"))), None)
        return {"version": rel.get("tag_name", ""), "url": rel.get("html_url", page),
                "notes": rel.get("body", "") or "", "download": exe}
    except urllib.error.HTTPError as ex:
        if ex.code != 404:
            raise
    for branch in ("main", "master"):
        try:
            v = _get(f"https://raw.githubusercontent.com/{REPO}/{branch}/version.txt").strip()
            if v:
                return {"version": v, "url": page, "notes": "", "download": None}
        except urllib.error.HTTPError:
            continue
    return {"version": "", "url": page, "notes": "", "download": None}


class UpdateChecker(QThread):
    done = Signal(dict)

    def run(self):
        try:
            info = check()
            info["newer"] = bool(info["version"]) and is_newer(info["version"])
            info["ok"] = True
        except Exception as ex:
            info = {"ok": False, "error": str(ex)}
        self.done.emit(info)
