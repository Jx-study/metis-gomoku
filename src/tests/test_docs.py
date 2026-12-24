"""架構文件提到的檔案、函數與示範資料，要與程式碼一致。"""
import html
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOC_PATH = "docs/architecture/index.html"
DIAGRAM_DIR = ROOT / "docs" / "architecture" / "diagrams"
SCENARIO_DIR = ROOT / "src" / "tests" / "scenarios"

SOURCE_EXTS = {".c", ".h", ".py", ".ts", ".tsx"}
FILE_NAME = re.compile(r"[\w.-]+\.(?:c|h|py|ts|tsx|json|yml|spec|css|html|txt)\b")
IDENTIFIER = re.compile(r"[A-Za-z_]\w+")
# 圖中的文字混有一般英文，只檢查看得出是程式名稱的寫法
CODE_LIKE = re.compile(r"\b(?:[a-z]+[A-Z]\w*|[A-Za-z]+_\w+)")
# 新增檔案時，這些位置應該有章節引用
COVERED = re.compile(r"(?:src/lib/|web/src/).+\.(?:c|tsx?)|src/[^/]+\.py")
NOT_COVERED = {"src/lib/ai_unity.c", "src/competition_chess.py", "web/src/main.tsx"}


def repo_files():
    listed = subprocess.run(["git", "-c", "core.quotepath=off", "ls-files", "--cached", "--others", "--exclude-standard"],
                            cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True).stdout
    return {f for f in listed.splitlines() if (ROOT / f).is_file()}


def read_doc():
    return (ROOT / DOC_PATH).read_text(encoding="utf-8")


# 章節 id -> (標題, 章節原始碼)
def parse_sections(text):
    found = re.findall(r'<section id="(\w+)">\s*<h2>(.*?)</h2>(.*?)</section>', text, re.S)
    return {sid: (title, body) for sid, title, body in found}


# 章節連結的檔案，目錄以 / 結尾；.c 連同同名的 .h
def cited_paths(body):
    paths = set()
    for path, is_dir in re.findall(r'data-src="([^"]+)"( data-dir)?', body):
        paths.add(path + "/" if is_dir else path)
        if path.endswith(".c"):
            paths.add(path[:-2] + ".h")
    return paths


def cites(paths, file):
    return any(file.startswith(p) if p.endswith("/") else file == p for p in paths)


def check_names(text, files):
    basenames = {Path(f).name for f in files}
    # 早期版本與量測工具留有舊名稱，不能當作名稱存在的依據
    sources = [ROOT / f for f in files
               if f.startswith(("src/", "web/src/")) and Path(f).suffix in SOURCE_EXTS
               and (not f.startswith("src/_bench/") or f == "src/_bench/bench.py")]
    words = set(IDENTIFIER.findall("\n".join(p.read_text(encoding="utf-8", errors="ignore") for p in sources)))
    errors = []

    def check(token, where):
        if FILE_NAME.fullmatch(token):
            if token not in basenames:
                errors.append(f"{where}提到的檔案不存在：{token}")
        elif IDENTIFIER.fullmatch(token) and token not in words:
            errors.append(f"{where}提到的名稱在原始碼中找不到：{token}")

    for title, body in parse_sections(text).values():
        for token in re.findall(r"<code>([^<]+)</code>", body):
            check(html.unescape(token), f"「{title}」")
        for path in cited_paths(body):
            if not path.endswith(".h") and not (ROOT / path).exists():
                errors.append(f"「{title}」連結的路徑不存在：{path}")

    for name in re.findall(r'src="diagrams/([^"]+)"', text):
        svg = DIAGRAM_DIR / name
        if not svg.exists():
            errors.append(f"圖不存在：{name}")
            continue
        shown = " ".join(re.findall(r">([^<>]+)<", svg.read_text(encoding="utf-8")))
        for token in set(FILE_NAME.findall(shown)) | set(CODE_LIKE.findall(shown)):
            check(token, f"圖 {name} ")
    return errors


def test_names_and_paths_exist():
    assert check_names(read_doc(), repo_files()) == []


def test_every_module_has_a_chapter():
    paths = set().union(*(cited_paths(body) for _title, body in parse_sections(read_doc()).values()))
    modules = {f for f in repo_files() if COVERED.fullmatch(f)} - NOT_COVERED
    assert sorted(f for f in modules if not cites(paths, f)) == []


def test_replay_matches_scenario():
    data = json.loads(re.search(r'id="replay-data">(.*?)</script>', read_doc(), re.S)[1])
    scenario = json.loads((SCENARIO_DIR / data["scenario"]).read_text(encoding="utf-8"))
    expected = [{k: s["expect"][k] for k in ("round", "moves", "can_undo")} for s in scenario["steps"]]
    shown = [{k: s[k] for k in ("round", "moves", "can_undo")} for s in data["steps"]]
    assert shown == expected
