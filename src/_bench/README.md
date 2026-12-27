# AI 引擎效能與正確性驗證工具

比對兩個版本的 `ai.dll`：一項改動有沒有加速、走法有沒有改變、棋力有沒有退步。
規則與狀態層的自動化測試在 `../tests/`（pytest），這裡只處理 pytest 測不到的部分。

入口是 `bench.py`，實作在 `lib/`。`python bench.py --help` 列出子命令，`python bench.py <子命令> --help` 顯示該命令的參數與判讀標準。

## 前置

`*.dll` 被 `.gitignore` 排除，本目錄只有原始碼與腳本，對照用的 dll 要自己編譯。基準 dll 不預先留著，量測前依當下要隔離的改動，從對應的提交現編一顆：

```bash
git show <commit>:src/ai.c > old.c
gcc -shared -o old.dll -fPIC old.c
```

`git show` 取出的是拆分前的單檔版本，直接編即可。若基準是拆分後的提交，用該提交自己的 `build.py` 編（見下方 `moves` 用法範例）。

- `../ai.dll` 是現行版，也是 `bench.py` 的預設對照組；基準 dll 找不到時會報錯
- 棋盤大小一律向 dll 問（`getBoardMax()`），盤面座標以中心點的偏移表示，改了 `types.h`（`../lib/types.h`）的 `BOARD_MAX` 之後腳本不需要跟著改
- 兩個 dll 的棋盤大小不同時會直接報錯
- `bench.py` 會把路徑轉成絕對路徑再交給子腳本，在哪個目錄執行都可以
- 本文件的範例都寫成在 `src/_bench/` 底下執行；`pytest` 例外，要在 repo 根目錄跑

## 子命令

| 子命令 | 回答的問題 | 實作 |
|---|---|---|
| `moves` | 走法有沒有變 | `lib/ab_fresh.py`（每盤面各開一個新 process）與它產生的 `lib/_one.py`；加 `--node-limit` 時為 `lib/replay_moves.py` |
| `strength` | 棋力有沒有退步 | `lib/selfplay.py`、`lib/openings_rif.py`（RIF 開局池，含旋轉與鏡像變體） |
| `duel` | 兩個設定誰比較強、多用多少 CPU | `lib/engine_duel.py`，對局流程與裁判重用 `lib/selfplay.py`、`lib/vs_brain.py` |
| `movestats` | 每手要等多久 | `lib/move_stats.py`（讀 `strength --stats` 的 CSV） |
| `budget` | 下一個該優化誰 | `lib/count_budget.py` |
| `cells` | `checkLine` 每次讀幾格 | `lib/count_cells.py` |
| `hotspots` | 各函數被呼叫幾次 | `lib/gen_profiled.py`、`lib/ai_profiled.c`、`lib/benchmark_ai.py` |

- `lib/positions.py` 是量測用盤面清單的唯一定義處，`budget` 與 `hotspots` 共用
- `lib/limited_engine.py` 負責節點上限、CPU 計時與 dll 複本，`duel` 與 `moves` 的局面檔模式共用
- `data/` 是內附的局面檔與開局檔，見下方「資料檔」
- `lib/ai_profiled.c` 是插樁的 wrapper 層，不含引擎邏輯的複本
- `lib/` 裡的模組都留著 `__main__` 區塊，除錯時可以 `python lib/count_budget.py` 直接跑，但文件與流程一律走 `bench.py`，路徑處理與參數檢查都在那裡

Zobrist 的正確性由 pytest 涵蓋（`../tests/test_zobrist.py`），測三件事：

- key 的位元熵
- 逐手 XOR 與整盤重算是否一致
- 不同手順走到同一盤面是否得到同一把 key

## 用法

```bash
python bench.py --help

# 走法有沒有變（基準：只差要隔離的那一項的提交，拆分前的單檔 ai.c 直接編）
git show <commit>:src/ai.c > base.c
gcc -shared -o base.dll -fPIC base.c
python bench.py moves ./base.dll        # 新版預設 ../ai.dll

# 若基準是拆分後的提交，取出該提交的 src/，用它自己的 build.py 編，模組清單才會對：
mkdir base_tree
git -C ../.. archive <commit> src | tar -x -C base_tree
python base_tree/src/utils/build.py
cp base_tree/src/ai.dll base.dll       # base_tree 用完可刪

# 用局面檔逐手比對走法、節點數與深度，兩邊設相同的節點上限
python bench.py moves ./base.dll ./new.dll --node-limit 20000 --jobs 8
python bench.py moves ./base.dll ./new.dll --node-limit 20000 --positions my.txt --show 5

# 多程序對打，兩邊各自設定節點上限
python bench.py duel ./new.dll@450000 ./base.dll@700000 --count 60 --jobs 6 --out result.json
# 對 Rapfi，執行檔自備
python bench.py duel ./new.dll@450000 rapfi@1000 --rapfi <執行檔路徑> --count 60 --jobs 6

# 棋力有沒有退步
cp ../ai.dll ./new.dll                 # 兩個路徑必須是不同檔案，new.dll 用完可刪
python bench.py strength ./base.dll ./new.dll [games] [--quiet] [--pgn out.pgn]

# 每手耗時與節點數；--node-limit 只套在新版，--target 把目標秒數換算成節點上限
python bench.py strength ./base.dll ./new.dll 208 --quiet --stats moves.csv --node-limit 700000
python bench.py movestats moves.csv --target 5

# 下一個該優化誰；budget/cells/hotspots 做文字插樁，量的是 ai_unity.c
# （unity build，一串 #include 各模組 .c，展開後供插樁腳本讀取，不用於正式編譯）
python bench.py budget                 # 量現行 ../lib/ai_unity.c
git show <commit>:src/ai.c > base.c
python bench.py budget base.c          # 量沒有增量表的歷史單檔版本，兩次輸出自己比

# checkLine 每次讀幾格；基準必須明確指定，通常取自拆分前的歷史提交
python bench.py cells base.c

# 各函數被呼叫幾次；插樁產物自動生成、量完刪除
python bench.py hotspots
```

pytest 讀 repo 根目錄的 `pytest.ini`，要在根目錄執行：

```bash
pytest src/tests/test_zobrist.py
```

## 局面檔比對（`moves --node-limit`）

- 不加 `--node-limit` 時，`moves` 只跑原本的三個盤面
- `--node-limit 0` 表示不限節點；`--positions` 可重複，預設為 `data/seq.txt` 與 `data/single.txt`
- 同一局連續的局面沿用置換表，換局才清空
- 走法、節點數、深度任一項不同就算差異；走法相同、兩邊都沒進主搜索、只有節點數不同時，另外計數
- 每局只列第一個差異。之後兩邊的置換表內容已經不同，後面的差異可能只是連帶結果
- 要重現某個差異，需從該局的第一個局面開始重播，單獨跑那一個局面不一定重現
- 第 2 手略過，因為引擎在這一手隨機落子
- 兩顆 dll 都要有 `setNodeLimit`、`getNodeLimit`、`getSearchNodes`、`getSearchDepth`

## 多程序對打（`duel`）

- `--openings` 指定開局檔，`--start` 與 `--count` 指定範圍，超出檔案的組數會報錯
- 每組開局下兩局，黑白互換；兩局不獨立，所以 95% 誤差以開局為單位
- 兩邊可以是同一顆 dll 配不同上限，工具會自動複製成不同檔名
- 裁判為 `lib/vs_brain.py` 的 Python Renju 裁判，含三三、四四、長連
- 下滿 160 手判和
- `--out` 的 JSON 含每局走法與每手的 `[手數, CPU, 節點數]`；`complete` 為 `false` 表示對打中止，只有部分結果
- 引擎當掉、Rapfi 逾時或異常結束時，整批中止並以非 0 結束，不計算得分率

CPU 用量：

- Windows 以 `QueryThreadCycleTime` 計執行緒週期數，其他平台以執行緒 CPU 時間計毫秒，兩種單位不能互比
- 週期數仍受其他程式與程序數影響，不要跨次比較絕對值；同一次執行的 A/B 比值較穩定，但也有波動，小差異不可採信

Rapfi：

- 只能放在 B 方，單執行緒，以 `max_node` 限制，不用毫秒
- 每組開局各開一個新程序，結果不受執行順序影響
- CPU 與節點數無法取得，只列最慢一手的實際時間

## 資料檔

| 檔案 | 內容 | 來源 |
|---|---|---|
| `data/seq.txt` | 60 局的連續局面，1,115 手 | 同一引擎深度 11 對深度 9 的對打，取深度 9 那一方的每一手 |
| `data/single.txt` | 510 個獨立局面，每局一個 | 上述對打的其他對局，以及引擎對 Rapfi 的對局，每局隨機抽一手 |
| `data/open_screen.json` | 300 組開局，5 到 9 手 | 由 RIF 開局隨機延伸，去除對稱重複，只留 Rapfi 判斷輪到方勝率在 30% 到 70% 的開局 |

局面檔每行一個局面，欄位以空白分隔，相鄰且局號相同的行視為同一局：

```
局號 手數 行棋方 子數 x y 顏色 x y 顏色 ...
```

- 手數為子數加 1；行棋方與顏色都是黑 1、白 2；座標從 0 開始

開局檔是 JSON，最外層為開局清單，每組開局是依落子順序排列的 `[x, y, 顏色]`，黑先交替，至少 3 手。

`open_screen.json` 已經用來挑選搜索參數，不能當正式驗證用的開局。

## 該用 `moves` 還是 `strength`

| 改動性質 | 用哪個 | 判準 |
|---|---|---|
| 行為保持（重構、整數化、效能優化） | `moves` | 走法必須完全相同 |
| 刻意改變棋力（權重、排序、搜索策略） | `strength` | 走法本來就會不同，只能看勝率 |
| 改變棋力，且要設節點上限、比較 CPU 或對 Rapfi | `duel` | 得分率與誤差，搭配 CPU 比 |

對調權重這類改動跑 `moves` 只會得到一堆 `DIFF`，對判斷棋力沒有幫助。

## 熱點量測

`hotspots` 判斷哪個函數被呼叫得最多。流程是生成、編譯、量測、刪除生成物，`bench.py` 一次做完：

- `lib/gen_profiled.py` 讀 `ai_unity.c`（unity build，一串 `#include "*.c"`）並展開成完整文字，
  把目標函數的定義改名為 `prof_real_*`，呼叫處維持原名，輸出 `lib/ai_profiled_core.generated.c`（不入版控）
- `lib/ai_profiled.c` 只是 wrapper：`#include` 生成檔，用原名定義同簽名的函數，
  記錄呼叫次數與耗時後轉呼叫 `prof_real_*`。連結時各模組內部的呼叫會綁到 wrapper
- 各模組原始碼不必修改，每次量測都重新生成

不能用 `#define evaluate prof_real_evaluate` 改名：那會把定義與內部呼叫一起改掉，內部呼叫跳過 wrapper，所有計數器恆為 0，編譯沒有警告。

目標函數若改名或改簽名，`gen_profiled.py` 會以非 0 結束並印出是哪個函數抽不到簽名。

插樁的函數：

- 搜索：`miniMax`（遞迴，只計次）、`vcfRootMate`、`vcfLeafMate`
- 候選與防守應手：`fbListLegalStar`、`fbListFours`、`fbListFoulMakers`
- 盤面：`fbEvaluate`、`fbScore`、`fbJudge`、`fbPlace`、`fbRemove`，算殺用的 `fbPlaceVcf`、`fbRemoveVcf`

`checkLine`、`genMoves`、`evaluate` 等直接讀盤面的函數只供規則入口與測試使用，搜索不經過它們，所以不插樁。

計時用 `QueryPerformanceCounter`；`clock()` 在 Windows 的粒度太粗，量 `fbPlace` 會全部讀成 0。

### 數字的意義

- 秒數是 inclusive 且互相巢狀的（`vcfLeafMate` 呼叫 `fbListFours` 與 `fbPlaceVcf`），不能相加當 100%
- 每一行讀作「該函數的總耗時佔這一手的比例」
- 呼叫數上萬的函數，秒數已經不能用，這些列會標 `*`：只讀呼叫數，工作量改用 `bench.py budget`

秒數失效是因為一對 `QueryPerformanceCounter` 比 `fbScore` 這種只有幾次陣列存取的函數還貴，插樁本身就蓋過被量的對象。

## 確定性指標

`checkLine` 單次只有幾十奈秒，這個尺度的計時不準：CPU 頻率、排程、cache 狀態、背景程序都會蓋過真正的差異，同一組執行檔重跑，新舊比值可以跳到連哪一版比較快都翻面。`budget` 與 `cells` 改量「做了多少工作」，數字跑幾次都一樣。

`bench.py budget` 量整場搜索，盤面取自 `lib/positions.py`，與 `hotspots` 同一組：

- 每個函數讀寫 `board` 與 `fastBoard` 各欄位幾次、各佔多少
- 主搜索每次落子平均改變幾格的棋型，這是增量維護的主要成本

`budget` 與 `hotspots` 都不設節點上限，此時搜索以 `MAX_DEPTH` 封頂，不會用到迭代加深的層數上限。

存取次數與呼叫數是自動計數，新增或改寫掃描會直接出現在報表，不必更新腳本：

- 次數依原始碼的寫法計算，編譯器會合併的重複讀取照樣算兩次
- 指標別名、`memset` 這類整塊操作、陣列傳入函數後改用別的參數名，這些存取無法計數，遇到就中止
- `fastboard.h` 的 `FastBoard` 新增陣列欄位時，要加進 `lib/count_budget.py` 的 `FIELDS`
- 落子的還原紀錄與整份複製的計數不計入
- 含舊增量表（原始碼有 `idxValid`）的歷史單檔版本會中止，改用該提交自己的 `_bench` 量

`../tests/test_bench_probes.py` 檢查 `budget`、`cells`、`hotspots` 的插樁對得到現行引擎。

`bench.py cells` 只量 `checkLine`，兩個版本對比。它不跑 `aiRound`，而是用固定種子隨機鋪子掃四個密度（子數 8、18、50、80）；基準必須明確指定（不再有隱含預設），通常是拆分前的單檔歷史版本：

```
每次 checkLine 讀取的盤面格數（確定性，重跑結果相同）

子數           before        after       比值
...

before = old.c（逐格掃描）
after  = ../lib/ai_unity.c（查表）
```

掃四個密度是因為兩種實作對密度的反應不同：查表版恆定（四方向各掃滿 10 格才能得到 3 進制索引，少讀一格索引就錯位），逐格掃描版隨盤面變密而略升（遇對手子或連續兩空格就 `break`，盤面越滿要掃越遠才停）。

做法與 `lib/gen_profiled.py` 相同：新版讀 `ai_unity.c` 展開後的各模組，基準若是拆分前的單檔 `ai.c` 則直接讀，只在存取處插一個計數器、原始碼本身不修改、每次執行重新生成。探針找不到對應位置時會以非 0 結束。

兩版若是同一種實作（都查表或都掃描），比值恆為 1.00x，腳本會直接說基準選錯了。

### 什麼時候用哪一種

| 想知道的事 | 用什麼 |
|---|---|
| 下一個該優化誰 | `bench.py budget` 的存取預算 |
| 某個改動讓工作變多還變少 | `bench.py budget`，或 `bench.py cells`（只針對 `checkLine`） |
| 各函數被呼叫幾次 | `bench.py hotspots` 的呼叫數欄 |
| 使用者實際等多久 | `bench.py moves` 的冷啟動秒數 |
| 每手最壞要等多久、節點上限該設多少 | `bench.py movestats` |

要證明某個函數變快了，看確定性證據。秒數只有在差異大到蓋過雜訊時才可用。

## 可能誤判的陷阱

**1. 同一個 process 內連續呼叫會互相污染。**

置換表跨呼叫保留，同一個 process 裡後面的盤面會吃到前面留下的 TT entry。

- 判斷走法有沒有變一律以 `bench.py moves` 為準，它每個盤面各開一個新 process
- `hotspots` 與 `budget` 是同 process 連跑，秒數只能看趨勢
- `budget` 的計數不受影響：污染改變的是搜索量，兩版跑同一組盤面時仍可比

**2. 基準版本要選對，否則會把多項改動算成一項。**

工作區若有尚未提交的改動，`git show HEAD:src/ai.c` 取到的不是「只差你這一項」的版本。要隔離單一改動，應該從當前版本只還原那一項當基準，而不是拿一個更舊的 commit。

**3. 耗時接近 0 的盤面是沒有搜索，不是搜索得快。**

`hotspots` 與 `budget` 的部分盤面有立即勝著，搜索入口的 `findForcedMove` 直接回傳，完全不進 `miniMax`，時間不能用來判斷搜索效能。要量搜索就看 `quiet-*` 那三個沒有立即勝著的盤面（`moves` 用的也是這組）。

**4. selfplay 的勝率解析度有限。**

引擎是確定性的（固定 Zobrist 種子、每局清 TT、開局腳本化），同一個開局永遠打同一盤棋。

- 局數開超過「開局數 × 2」只是重播
- 配對設計（每個開局黑白各打一次）會消掉開局與先手的偏差
- 解析度該以配對差異估算，不是拿總局數套二項式標準誤
- 個位數百分點的差異這個 harness 分辨不出來

## 判讀標準

- **走法**（`moves`）：行為保持型的改動應該全部場景 `OK`。出現 `DIFF` 先確認不是陷阱 1、2，再當成退步處理。
- **工作量**（`budget`、`cells`）：涉及掃描方式的改動先看存取格數。`moves` 的冷啟動秒數只有在差異大到蓋過雜訊時才可用。
- **棋力**（`strength`）：勝率只當迴歸看有沒有明顯變差。要證明某項改動有效，看不受勝率雜訊影響的直接證據，例如算殺類改動量「假勝次數」。
