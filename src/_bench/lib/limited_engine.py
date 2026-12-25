"""把 dll 包成有節點上限、會記錄每手成本的引擎，供 duel 與 moves 的局面檔模式使用。"""
import contextlib
import ctypes
import os
import shutil
import sys
import tempfile
import time

import selfplay

IS_WINDOWS = sys.platform == "win32"
CPU_UNIT = "百萬週期" if IS_WINDOWS else "毫秒"
CPU_SCALE = 1e6   # 週期換成百萬週期，奈秒換成毫秒

REQUIRED = ("setNodeLimit", "getNodeLimit", "getSearchNodes", "getSearchDepth")


class EngineError(Exception):
    pass


def make_cpu_timer():
    """回傳讀取目前執行緒 CPU 用量的函數，Windows 為週期數，其他平台為奈秒。"""
    if not IS_WINDOWS:
        return time.thread_time_ns
    # thread_time 在 Windows 的粒度約 16 毫秒，量不出單手
    query = ctypes.WinDLL("kernel32", use_last_error=True).QueryThreadCycleTime
    query.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulonglong)]
    query.restype = ctypes.c_int
    current_thread = ctypes.c_void_p(-2)

    def read():
        cycles = ctypes.c_ulonglong()
        if not query(current_thread, ctypes.byref(cycles)):
            raise ctypes.WinError(ctypes.get_last_error())
        return cycles.value
    return read


def load(path, node_limit):
    """載入 dll 並設定節點上限，缺少必要函數時拋出 EngineError。"""
    try:
        lib = selfplay.load(path)
    except (OSError, SystemExit) as e:
        raise EngineError(f"無法載入 {path}：{e}") from e
    missing = [name for name in REQUIRED if not hasattr(lib, name)]
    if missing:
        raise EngineError(f"{path} 缺少 {'、'.join(missing)}，請改用支援節點上限的版本")
    lib.getNodeLimit.restype = ctypes.c_longlong
    lib.setNodeLimit(node_limit)
    if lib.getNodeLimit() != node_limit:
        raise EngineError(f"{path} 的節點上限設定失敗：{lib.getNodeLimit()}")
    return lib


@contextlib.contextmanager
def private_copies(*paths):
    """各複製成不同檔名。ctypes 對同一路徑只載入一次，兩方會共用置換表。"""
    folder = tempfile.mkdtemp(prefix="bench_")
    try:
        copies = []
        for i, path in enumerate(paths):
            copy = os.path.join(folder, f"{i}_{os.path.basename(path)}")
            shutil.copyfile(path, copy)
            copies.append(copy)
        yield copies
    finally:
        shutil.rmtree(folder, ignore_errors=True)


class LimitedEngine:
    """介面與 dll 相同，可直接交給 play_game。log 每手一筆 [手數, CPU, 節點]。"""

    def __init__(self, path, node_limit):
        self.lib = load(path, node_limit)
        self.read_cpu = make_cpu_timer()
        self.log = []

    def initTranspositionTable(self):
        self.lib.initTranspositionTable()

    def aiRound(self, board, player, round_no, x, y):
        start = self.read_cpu()
        self.lib.aiRound(board, player, round_no, x, y)
        cpu = self.read_cpu() - start
        self.log.append([round_no, cpu, self.lib.getSearchNodes()])

    def take_log(self):
        log, self.log = self.log, []
        return log
