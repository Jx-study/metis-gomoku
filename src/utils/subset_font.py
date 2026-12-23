"""把中文字型裁成介面實際用到的字元，輸出到 src/assets/fonts/。

用法（從 src/ 執行）：

    python utils/subset_font.py <來源字型檔>

來源用 Noto Sans TC（SIL OFL 1.1），可變字型會固定在 Regular（wght 400）；
選角色的「執黑／執白」另外輸出 Bold（wght 700），需要可變字型。
字元取自 TEXT_SOURCES 的字串常值、網頁版原始碼，加上可列印 ASCII；改了介面文字後要重跑，
`test_gomoku_ui.py` 會檢查內附字型是否涵蓋所有介面文字。
"""
import io
import os
import re
import sys
import tokenize

SRC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEXT_SOURCES = ["Gomoku.py", "gomoku_ui.py"]
WEB_DIR = os.path.join(os.path.dirname(SRC_DIR), "web")
OUT_PATH = os.path.join(SRC_DIR, "assets", "fonts", "NotoSansTC-Subset.ttf")
BOLD_OUT_PATH = os.path.join(SRC_DIR, "assets", "fonts", "NotoSansTC-Bold-Subset.ttf")
BOLD_TEXT = "執黑白"

# f-string 在 3.12 起拆成 FSTRING_MIDDLE，之前整段是 STRING
_TEXT_TOKENS = {tokenize.STRING} | ({tokenize.FSTRING_MIDDLE} if hasattr(tokenize, "FSTRING_MIDDLE") else set())


# 網頁版不分析語法，去掉 // 註解後的非 ASCII 字元全部收
def web_characters():
    paths = [os.path.join(WEB_DIR, "index.html")]
    for root, _dirs, names in os.walk(os.path.join(WEB_DIR, "src")):
        paths += [os.path.join(root, n) for n in names if n.endswith((".ts", ".tsx"))]
    chars = set()
    for path in paths:
        with open(path, encoding="utf-8") as f:
            source = re.sub(r"(^|\s)//.*", "", f.read(), flags=re.M)
        chars |= {c for c in source if ord(c) > 0x7E}
    return chars


def ui_characters():
    chars = {chr(c) for c in range(0x20, 0x7F)}
    for name in TEXT_SOURCES:
        with open(os.path.join(SRC_DIR, name), encoding="utf-8") as f:
            source = f.read()
        for tok in tokenize.generate_tokens(io.StringIO(source).readline):
            if tok.type in _TEXT_TOKENS:
                chars |= {c for c in tok.string if ord(c) > 0x7E}
    return chars | web_characters()


def write_subset(source_path, weight, text, out_path):
    from fontTools.ttLib import TTFont
    from fontTools.subset import Options, Subsetter
    from fontTools.varLib import instancer

    font = TTFont(source_path)
    if "fvar" in font:
        font = instancer.instantiateVariableFont(font, {"wght": weight}, updateFontNames=True)
    options = Options()
    options.name_IDs = ["*"]            # 保留版權與授權欄位
    subsetter = Subsetter(options)
    subsetter.populate(text="".join(sorted(text)))
    subsetter.subset(font)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    font.save(out_path)
    print(f"{out_path}: {len(text)} 字, {os.path.getsize(out_path)} bytes")


def main(source_path):
    write_subset(source_path, 400, ui_characters(), OUT_PATH)
    write_subset(source_path, 700, BOLD_TEXT, BOLD_OUT_PATH)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
