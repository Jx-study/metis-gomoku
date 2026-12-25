#include <stdbool.h>
#include <string.h>

#include "search.h"
#include "boardstate.h"
#include "vcf.h"
#include "zobrist.h"

// 分數一律以行棋方視角計，勝負分數為 MATE_SCORE 減去距根節點的手數
// MATE_SCORE 要高於靜態評估的理論上界，兩者才不會混淆
#define MATE_SCORE 10000000
#define DECIDED_SCORE 9999000       // 絕對值不低於此值表示勝負已定，不是靜態評估
#define INF_SCORE (MATE_SCORE + 1)

#define MAX_PLY 200                 // 距根節點的手數上限
#define MAX_ITERATIONS 60           // 有節點上限時迭代加深的層數上限
#define SOFT_LIMIT_PERCENT 60       // 用掉這個比例的節點後不再加深
#define ASPIRATION_WINDOW 1500      // 根節點窄窗的半寬
#define ASPIRATION_MIN_DEPTH 4
#define ROOT_WIDTH 40               // 根節點一般手的名次上限
#define ABORT_WIDTH 16              // 中止時可改下的未證明手，名次須在此值以內
#define NODE_WIDTH 16               // 其他節點已搜滿這個數量後，不再搜一般手
#define LATE_MOVE_BASE 4            // null window 下的上限為此值加深度平方
#define LMR_MIN_DEPTH 2
#define LMR_ROOT_MIN_DEPTH 3
#define FUTILITY_DEPTH 3            // 靜態分剪枝的最大深度
#define FUTILITY_MARGIN 1000
#define LEAF_VCF_NODES 50           // 單次葉節點算殺的節點預算

// 排序加分，只加給低於 FORCING_SCORE 的手
#define TT_MOVE_SCORE (1 << 30)
#define KILLER_BONUS_FIRST 3000
#define KILLER_BONUS_SECOND 2000
#define HISTORY_MAX 4000            // 歷史分數的絕對值上限
#define HISTORY_BONUS_MAX 800
#define HISTORY_BONUS_SCALE 8       // 剪枝加分為此值乘以深度平方
#define HISTORY_DECAY 4             // 每手開始時歷史分數除以此值
#define MAX_TRIED 64                // 剪枝時最多扣分的手數

// score 供排序，含排序加分；base 為原始的 fbScore
typedef struct { int cell, score, base; } Candidate;

static inline Candidate makeCandidate(int c, int player) {
    int score = fbScore(&fastBoard, c, player);
    return (Candidate){c, score, score};
}

static long long nodeLimit = 0;       // 0 表示不限
static long long searchNodes = 0;
static bool searchStopped = false;    // 設起後整棵搜索逐層退出，不再寫置換表
static int searchDepth = 0;

static int rootMove = -1;             // 目前採用的手，中止時直接回傳
static int rootScore = 0;             // rootMove 的分數；沒有搜索也沒有必勝時為 0
static int lostScores[FB_CELLS];      // 根節點手已證明必敗時的最低分數，0 表示未證明；與深度無關

// 每層最近造成剪枝的兩個手，新的在前，-1 表示無記錄
static short killers[MAX_PLY + 2][2];
// [行棋方][格]：造成剪枝的手加分，排在它前面的一般手扣分
static int history[2][FB_CELLS];

void setNodeLimit(long long limit) { nodeLimit = limit > 0 ? limit : 0; }
long long getNodeLimit(void) { return nodeLimit; }
long long getSearchNodes(void) { return searchNodes; }
int getSearchDepth(void) { return searchDepth; }
int getSearchScore(void) { return rootScore; }

void initTranspositionTable(void) {
    clearHashTable();
    clearVcfTable();
    memset(history, 0, sizeof(history));
}

// 計入一個節點，超過上限就設 searchStopped 並回傳 false
static inline bool countNode(void) {
    searchNodes++;
    if (nodeLimit > 0 && searchNodes > nodeLimit) searchStopped = true;
    return !searchStopped;
}

static inline int countOf(int player, int cls) {
    return fastBoard.counts.setCount[player - 1][cls];
}

static inline bool isLegal(int c, int player) {
    return player == 2 || fbJudge(&fastBoard, c, 1) >= 1;
}

// 雙方都沒有成五點時，player 先手落下即必勝的格，沒有時回傳 -1
// 成五點要靠長連才湊滿兩個的不算，白棋的這種手由算殺處理
static int findWinningFour(int player) {
    // 同一條線的雙四歸在 FB_FOUR，黑棋下在那裡是四四禁手
    int last = player == 2 ? FB_FOUR : FB_DOUBLE_FOUR;
    uint8_t cells[FB_CELLS];
    int n = fbListCells(&fastBoard, player - 1, FB_LIVE_FOUR, last, cells);
    for (int i = 0; i < n; i++) {
        if (fbMakesTwoFives(&fastBoard, cells[i], player) && isLegal(cells[i], player)) return cells[i];
    }
    return -1;
}

// 置換表的勝負分數改以該局面起算，不同層命中時距離才正確
static inline int scoreToHash(int score, int ply) {
    if (score >= DECIDED_SCORE) return score + ply;
    if (score <= -DECIDED_SCORE) return score - ply;
    return score;
}

static inline int scoreFromHash(int score, int ply) {
    if (score >= DECIDED_SCORE) return score - ply;
    if (score <= -DECIDED_SCORE) return score + ply;
    return score;
}

// 自然對數乘以 1024 取整；用整數計算，各平台的捨入才會相同
static const int LOG_1024[64] = {
    0, 0, 710, 1125, 1420, 1648, 1835, 1993, 2129, 2250, 2358, 2455, 2545, 2627, 2702, 2773,
    2839, 2901, 2960, 3015, 3068, 3118, 3165, 3211, 3254, 3296, 3336, 3375, 3412, 3448, 3483, 3516,
    3549, 3580, 3611, 3641, 3670, 3698, 3725, 3751, 3777, 3803, 3827, 3851, 3875, 3898, 3921, 3943,
    3964, 3985, 4006, 4026, 4046, 4066, 4085, 4104, 4122, 4140, 4158, 4175, 4193, 4210, 4226, 4243,
};

// 靠後的手減少的深度，四捨五入
// 公式為 ln(depth) * ln(searched) / 2
static inline int lateMoveReduction(int depth, int searched) {
    int d = depth > 63 ? 63 : depth;
    int i = searched > 63 ? 63 : searched;
    return (LOG_1024[d] * LOG_1024[i] + (1 << 20)) >> 21;
}

// 5x5 內有子的合法手，分數為 fbScore
static int genAll(int player, Candidate *moves) {
    uint8_t cells[FB_CELLS];
    int n = fbListLegal(&fastBoard, player, cells);
    for (int i = 0; i < n; i++) moves[i] = makeCandidate(cells[i], player);
    return n;
}

// 對手下一手能在 threat 做出兩個成五點時的應手
// 有效的只有佔住該格、擋在成四的線上、自己先衝四，或使該格變成黑棋禁手
static int genDefences(int player, int threat, Candidate *moves) {
    uint8_t cells[1 + FB_FOUR_LINE_CELLS + 2 * FB_CELLS];
    cells[0] = (uint8_t)threat;
    int total = 1;
    total += fbListFourLines(&fastBoard, threat, 3 - player, cells + total);
    total += fbListFours(&fastBoard, player, cells + total);
    if (player == 2) total += fbListFoulMakers(&fastBoard, threat, cells + total);

    bool seen[FB_CELLS] = {false};
    int n = 0;
    for (int i = 0; i < total; i++) {
        int c = cells[i];
        if (seen[c]) continue;
        seen[c] = true;
        if (isLegal(c, player)) moves[n++] = makeCandidate(c, player);
    }
    return n;
}

// 加上排序分數，置換表手排第一
static void addOrderBonus(Candidate *moves, int count, int player, int ply, int hashMove) {
    for (int i = 0; i < count; i++) {
        int c = moves[i].cell;
        if (c == hashMove) {
            moves[i].score = TT_MOVE_SCORE;
            continue;
        }
        if (moves[i].base >= FORCING_SCORE) continue;
        if (c == killers[ply][0]) moves[i].score += KILLER_BONUS_FIRST;
        else if (c == killers[ply][1]) moves[i].score += KILLER_BONUS_SECOND;
        moves[i].score += history[player - 1][c];
    }
}

// 把 moves[first..count) 的最高分換到 first
// 同分取格號小者
static inline void selectBest(Candidate *moves, int first, int count) {
    int best = first;
    for (int i = first + 1; i < count; i++) {
        if (moves[i].score > moves[best].score ||
            (moves[i].score == moves[best].score && moves[i].cell < moves[best].cell)) best = i;
    }
    Candidate m = moves[first];
    moves[first] = moves[best];
    moves[best] = m;
}

// 威脅類別看不到的四，只有白棋才有
static inline FbSet overlineFours(int player) {
    return player == 2 ? fbOverlineFours(&fastBoard) : (FbSet){{0}};
}

// overline 為 overlineFours 的結果，每個節點只算一次
// 成四、做三，或佔住對手能做出活四與雙四的格，不受剪枝限制
static inline bool isForcing(int c, int player, const FbSet *overline) {
    int mine = fastBoard.cls[c][player - 1], theirs = fastBoard.cls[c][2 - player];
    if (mine >= FB_LIVE_FOUR && mine <= FB_FOUR) return true;
    if (theirs >= FB_LIVE_FOUR && theirs <= FB_DOUBLE_FOUR) return true;
    return fbMakesThree(&fastBoard, c, player) || fbInSet(overline, c);
}

// 只留下 moves[first..count) 中的強制手，回傳新的總數
static int keepForcing(Candidate *moves, int first, int count, int player, const FbSet *overline) {
    int n = first;
    for (int i = first; i < count; i++) {
        if (isForcing(moves[i].cell, player, overline)) moves[n++] = moves[i];
    }
    return n;
}

// 造成剪枝的手記為 killer 並加歷史分，先搜過卻沒剪枝的一般手扣分
static void recordCutoff(int player, int ply, int depth, int c, const int *tried, int triedCount) {
    if (killers[ply][0] != c) {
        killers[ply][1] = killers[ply][0];
        killers[ply][0] = (short)c;
    }
    int bonus = HISTORY_BONUS_SCALE * depth * depth;
    if (bonus > HISTORY_BONUS_MAX) bonus = HISTORY_BONUS_MAX;
    int *scores = history[player - 1];
    scores[c] += bonus - scores[c] * bonus / HISTORY_MAX;
    for (int i = 0; i < triedCount; i++) {
        int t = tried[i];
        scores[t] -= bonus + scores[t] * bonus / HISTORY_MAX;
    }
}

static int leafScore(int board[BOARD_MAX][BOARD_MAX], int player, int beta, int ply) {
    int score = fbEvaluate(&fastBoard, player);
    // 算殺只會讓行棋方更好，靜態分已能剪枝就不必算
    if (score >= beta) return score;
    int budget = LEAF_VCF_NODES, used;
    if (nodeLimit > 0 && nodeLimit - searchNodes < budget) budget = (int)(nodeLimit - searchNodes);
    int mate = vcfLeafMate(board, player, budget, &used);
    if (used > budget) {
        used = budget;
        // 因剩餘節點不足而沒算完，結果不可採用
        if (budget < LEAF_VCF_NODES) {
            searchNodes = nodeLimit + 1;
            searchStopped = true;
            return 0;
        }
    }
    searchNodes += used;
    return mate > 0 ? MATE_SCORE - ply - mate : score;
}

static int answerFive(int board[BOARD_MAX][BOARD_MAX], int player, int depth, int alpha, int beta, int ply);
static int searchMoves(int board[BOARD_MAX][BOARD_MAX], int player, int depth, int alpha, int beta, int ply,
                       int threat, int hashMove, unsigned long long key);

// Alpha-Beta，negamax 形式
// player 為行棋方，回傳其視角的分數
static int miniMax(int board[BOARD_MAX][BOARD_MAX], int player, int depth, int alpha, int beta, int ply) {
    // 超過上限就停止；中止路徑的回傳值不會被採用
    if (!countNode()) return 0;

    // 三手內分出勝負的局面不必展開
    int opponent = 3 - player;
    if (countOf(player, FB_FIVE) > 0) return MATE_SCORE - ply - 1;
    if (fastBoard.counts.stones[0] + fastBoard.counts.stones[1] == FB_CELLS) return 0;
    if (countOf(opponent, FB_FIVE) > 0) return answerFive(board, player, depth, alpha, beta, ply);
    if (findWinningFour(player) >= 0) return MATE_SCORE - ply - 3;

    // 視窗收窄到這個局面可能的最差與最好勝負分數
    if (alpha < -(MATE_SCORE - ply - 2)) alpha = -(MATE_SCORE - ply - 2);
    if (beta > MATE_SCORE - ply - 3) beta = MATE_SCORE - ply - 3;
    if (alpha >= beta) return alpha;

    if (depth <= 0 || ply >= MAX_PLY - 2) return leafScore(board, player, beta, ply);

    // 勝負已定的分數與深度無關，深度不足也能採用
    bool pv = beta - alpha > 1;
    unsigned long long key = positionKey(player);
    const HashEntry *entry = lookupHashEntry(key);
    int hashMove = -1;
    if (entry != NULL) {
        if (entry->move != NO_HASH_MOVE) hashMove = entry->move;
        int score = scoreFromHash(entry->score, ply);
        bool decided = score >= DECIDED_SCORE || score <= -DECIDED_SCORE;
        if ((entry->depth >= depth && !pv) || decided) {
            if (entry->flag == HASH_EXACT) return score;
            if (entry->flag == HASH_LOWER && score >= beta) return score;
            if (entry->flag == HASH_UPPER && score <= alpha) return score;
        }
    }

    // Reverse futility：靜態分扣掉餘裕仍越過邊界，不必生成候選
    // 深度 1 只剩自己的一手，改為加上這一手的增益
    int threat = findWinningFour(opponent);
    if (!pv && threat < 0 && depth <= FUTILITY_DEPTH && beta < DECIDED_SCORE && alpha > -DECIDED_SCORE) {
        int margin = depth == 1 ? -FUTILITY_MARGIN : FUTILITY_MARGIN * (depth - 1);
        int score = fbEvaluate(&fastBoard, player) - margin;
        if (score >= beta) return score;
    }
    return searchMoves(board, player, depth, alpha, beta, ply, threat, hashMove, key);
}

// 搜索剛落子後的局面，回傳落子方視角的分數；depth 與 ply 屬於子節點
// PVS：首個候選用完整視窗
// 其餘先減深並以 null window 探測，超過 alpha 才重搜
static int searchChild(int board[BOARD_MAX][BOARD_MAX], int opponent, int depth, int reduction,
                       int alpha, int beta, int ply, bool first) {
    if (first) return -miniMax(board, opponent, depth, -beta, -alpha, ply);
    int score = -miniMax(board, opponent, depth - reduction, -alpha - 1, -alpha, ply);
    if (score > alpha && reduction > 0 && !searchStopped) {
        score = -miniMax(board, opponent, depth, -alpha - 1, -alpha, ply);
    }
    if (score > alpha && score < beta && !searchStopped) {
        score = -miniMax(board, opponent, depth, -beta, -alpha, ply);
    }
    return score;
}

// 對手有成五點，只能擋；應手唯一，不減少深度
static int answerFive(int board[BOARD_MAX][BOARD_MAX], int player, int depth, int alpha, int beta, int ply) {
    int opponent = 3 - player;
    int lost = -(MATE_SCORE - ply - 2);
    if (countOf(opponent, FB_FIVE) >= 2) return lost;
    int c = fbFirstCell(&fastBoard, opponent - 1, FB_FIVE);
    if (!isLegal(c, player)) return lost;
    if (ply >= MAX_PLY - 2) return fbEvaluate(&fastBoard, player);
    playStone(board, c, player);
    int score = -miniMax(board, opponent, depth, -beta, -alpha, ply + 1);
    takeBack(board, c, player);
    return score;
}

// 一般手的數量上限，null window 時依深度收緊
static inline int quietMoveLimit(int depth, bool pv) {
    int limit = LATE_MOVE_BASE + depth * depth;
    return pv || limit > NODE_WIDTH ? NODE_WIDTH : limit;
}

// 非根節點的減深量，強制手減半，pv 節點少減一層
static inline int nodeReduction(int depth, int searched, bool forcing, bool pv) {
    if (searched == 0 || depth < LMR_MIN_DEPTH) return 0;
    int reduction = lateMoveReduction(depth, searched);
    if (forcing) reduction /= 2;
    if (pv && reduction > 0) reduction--;
    return reduction > depth - 1 ? depth - 1 : reduction;
}

// 逐一搜索候選並寫入置換表
// threat 不是 -1 時必須先化解對手在該格的必勝手
static int searchMoves(int board[BOARD_MAX][BOARD_MAX], int player, int depth, int alpha, int beta, int ply,
                       int threat, int hashMove, unsigned long long key) {
    int opponent = 3 - player;
    bool pv = beta - alpha > 1, danger = threat >= 0;
    int notBlocked = -(MATE_SCORE - ply - 4);
    int alphaOrig = alpha;

    Candidate moves[FB_CELLS];
    int count = danger ? genDefences(player, threat, moves) : genAll(player, moves);
    addOrderBonus(moves, count, player, ply, hashMove);

    FbSet overline = overlineFours(player);
    int quietLimit = quietMoveLimit(depth, pv);
    int bestScore = -INF_SCORE, bestMove = -1, searched = 0;
    int tried[MAX_TRIED], triedCount = 0;
    for (int i = 0; i < count; i++) {
        selectBest(moves, i, count);
        int c = moves[i].cell;
        bool forcing = c == hashMove || isForcing(c, player, &overline);
        bool quiet = !forcing && !danger;
        if (quiet && searched >= quietLimit && bestScore > -DECIDED_SCORE) {
            // 條件只會越來越嚴，後面的一般手也不必搜
            count = keepForcing(moves, i + 1, count, player, &overline);
            continue;
        }

        playStone(board, c, player);
        // 沒有化解威脅也沒有先衝四，對手下一手必勝，不必展開
        bool refuted = danger && countOf(player, FB_FIVE) == 0 && findWinningFour(opponent) >= 0;
        int score = notBlocked;
        if (refuted) {
            countNode();
        } else {
            int reduction = danger ? 0 : nodeReduction(depth, searched, forcing, pv);
            score = searchChild(board, opponent, depth - 1, reduction, alpha, beta, ply + 1, searched == 0);
            searched++;
        }
        takeBack(board, c, player);
        // 盤面與 key 已還原；子樹不完整，不可寫入置換表
        if (searchStopped) return 0;

        if (score > bestScore) {
            bestScore = score;
            bestMove = c;
        }
        if (score > alpha) alpha = score;
        if (alpha >= beta) {
            // 原始分數達到門檻的手本來就排在前面，不必記錄
            if (!refuted && moves[i].base < FORCING_SCORE) recordCutoff(player, ply, depth, c, tried, triedCount);
            break;
        }
        if (quiet && triedCount < MAX_TRIED) tried[triedCount++] = c;
    }
    if (bestMove < 0) return danger ? notBlocked : 0;

    int flag = HASH_EXACT;
    if (bestScore >= beta) flag = HASH_LOWER;
    else if (bestScore <= alphaOrig) flag = HASH_UPPER;
    storeHashEntry(key, depth, scoreToHash(bestScore, ply), flag, bestMove);
    return bestScore;
}

static void setRootMove(int c, int score) {
    rootMove = c;
    rootScore = score;
}

// 不必進主搜索的手：成五、擋五、必勝的四、連續衝四
// 找到時設定 rootMove 並回傳 true
static bool findForcedMove(int board[BOARD_MAX][BOARD_MAX], int player) {
    int opponent = 3 - player;
    if (countOf(player, FB_FIVE) > 0) {
        setRootMove(fbFirstCell(&fastBoard, player - 1, FB_FIVE), MATE_SCORE - 1);
        return true;
    }
    if (countOf(opponent, FB_FIVE) > 0) {
        uint8_t cells[FB_CELLS];
        int n = fbListCells(&fastBoard, opponent - 1, FB_FIVE, FB_FIVE, cells);
        for (int i = 0; i < n; i++) {
            if (!isLegal(cells[i], player)) continue;
            setRootMove(cells[i], 0);
            return true;
        }
        return false;   // 黑棋擋不了，任何手都輸
    }
    int c = findWinningFour(player);
    int mate = c >= 0 ? 3 : vcfRootMate(board, player, &c);
    if (mate == 0) return false;
    setRootMove(c, MATE_SCORE - mate);
    return true;
}

// 鄰域內沒有合法手時的保底：全盤合法手中分數最高者，沒有時回傳 -1
static int findAnyMove(int player) {
    Candidate moves[FB_CELLS];
    int n = 0;
    for (int c = 0; c < FB_CELLS; c++) {
        if (fbJudge(&fastBoard, c, player) >= 1) moves[n++] = makeCandidate(c, player);
    }
    if (n == 0) return -1;
    selectBest(moves, 0, n);
    return moves[0].cell;
}

static void moveToFront(Candidate *moves, int index) {
    Candidate m = moves[index];
    memmove(&moves[1], &moves[0], index * sizeof(Candidate));
    moves[0] = m;
}

// 以視窗 (alpha, beta) 搜一遍根節點候選，回傳最高分並寫入其位置
static int searchRootMoves(int board[BOARD_MAX][BOARD_MAX], int player, int depth, int alpha, int beta,
                           const Candidate *moves, int count, int *bestIndex) {
    int alphaOrig = alpha, bestScore = -INF_SCORE, searched = 0;
    *bestIndex = 0;
    FbSet overline = overlineFours(player);
    for (int i = 0; i < count; i++) {
        int c = moves[i].cell;
        // 根節點候選不多，強制手放寬為分數達到門檻即可
        bool forcing = moves[i].score >= FORCING_SCORE || fbInSet(&overline, c);
        if (i >= ROOT_WIDTH && !forcing && bestScore > -DECIDED_SCORE) continue;

        int reduction = 0;
        if (searched > 0 && depth >= LMR_ROOT_MIN_DEPTH && !forcing) {
            reduction = lateMoveReduction(depth, searched) - 1;
            if (reduction < 0) reduction = 0;
            if (reduction > depth - 1) reduction = depth - 1;
        }
        playStone(board, c, player);
        int score = searchChild(board, 3 - player, depth - 1, reduction, alpha, beta, 1, searched == 0);
        takeBack(board, c, player);
        if (searchStopped) break;

        searched++;
        // 分數不高於 alpha 時是上界，仍足以證明必敗
        if (score <= -DECIDED_SCORE && score < lostScores[c]) lostScores[c] = score;
        if (score > bestScore) {
            bestScore = score;
            *bestIndex = i;
            // 不高於 alpha 的分數只是上界，不能據以換手
            if (score > alphaOrig) setRootMove(c, score);
        }
        if (score > alpha) alpha = score;
        if (alpha >= beta) break;
    }
    return bestScore;
}

// 中止時若採用的手已知必敗，改下排序靠前、還沒證明必敗的手
// 沒有這種手時，改下估計撐得最久的必敗手；分數是上界，實際可能更早輸
// 沒搜完不能宣稱必敗，分數退回上一個完成層；全部必敗時保留原分數
static void avoidLostMove(const Candidate *moves, int count, int completedScore) {
    if (lostScores[rootMove] == 0) return;
    int longest = rootMove;
    for (int i = 0; i < count; i++) {
        int c = moves[i].cell;
        if (lostScores[c] == 0) {
            setRootMove(i < ABORT_WIDTH ? c : longest, completedScore);
            return;
        }
        if (lostScores[c] > lostScores[longest]) longest = c;
    }
    rootMove = longest;
}

// 完整搜索一層，最佳手移到 moves 首位並回傳分數
// completedScore 為上一個完成層的分數，還沒有時為 0
// 中途中止時提前返回，回傳值不可採用
static int searchIteration(int board[BOARD_MAX][BOARD_MAX], int player, int depth, int completedScore,
                           Candidate *moves, int count) {
    // Aspiration：以上一層分數為中心開窄窗，勝負已定時不會再加深
    int alpha = -INF_SCORE, beta = INF_SCORE;
    if (depth >= ASPIRATION_MIN_DEPTH) {
        alpha = completedScore - ASPIRATION_WINDOW;
        beta = completedScore + ASPIRATION_WINDOW;
    }
    while (true) {
        int bestIndex;
        int bestScore = searchRootMoves(board, player, depth, alpha, beta, moves, count, &bestIndex);
        if (searchStopped) {
            avoidLostMove(moves, count, completedScore);
            return completedScore;
        }
        // 分數落在窗外只是界，放寬失敗的一側重搜
        if (bestScore <= alpha && alpha > -INF_SCORE) {
            alpha = -INF_SCORE;
            continue;
        }
        moveToFront(moves, bestIndex);
        if (bestScore >= beta && beta < INF_SCORE) {
            beta = INF_SCORE;
            continue;
        }
        setRootMove(moves[0].cell, bestScore);
        searchDepth = depth;
        return bestScore;
    }
}

// 決定 rootMove；沒有合法手時維持 -1
static void searchRoot(int board[BOARD_MAX][BOARD_MAX], int player) {
    if (findForcedMove(board, player)) return;

    Candidate moves[FB_CELLS];
    int count = genAll(player, moves);
    if (count == 0) {
        rootMove = findAnyMove(player);
        return;
    }
    for (int i = 0; i < count; i++) selectBest(moves, i, count);
    rootMove = moves[0].cell;
    if (count == 1) return;

    // 迭代加深：每層用上一層的最佳手改善排序
    int maxDepth = nodeLimit > 0 ? MAX_ITERATIONS : MAX_DEPTH + (player == 1 ? 1 : 0);
    // 先除再乘，極大的上限才不會溢位
    long long softLimit = nodeLimit / 100 * SOFT_LIMIT_PERCENT + nodeLimit % 100 * SOFT_LIMIT_PERCENT / 100;
    int score = 0;
    for (int depth = 1; depth <= maxDepth; depth++) {
        score = searchIteration(board, player, depth, score, moves, count);
        if (searchStopped || score >= DECIDED_SCORE || score <= -DECIDED_SCORE) break;
        // 剩下的節點多半搜不完下一層
        if (nodeLimit > 0 && searchNodes > softLimit) break;
    }
}

// 每手重設的狀態；歷史分數只衰減，沿用到同一局的下一手
static void resetSearchState(void) {
    searchNodes = 0;
    searchStopped = false;
    searchDepth = 0;
    setRootMove(-1, 0);
    resetVcfNodes();
    memset(killers, -1, sizeof(killers));
    memset(lostScores, 0, sizeof(lostScores));
    for (int p = 0; p < 2; p++) {
        for (int c = 0; c < FB_CELLS; c++) history[p][c] /= HISTORY_DECAY;
    }
}

void findBestMove(int board[BOARD_MAX][BOARD_MAX], int player, int *bestX, int *bestY) {
    static bool tablesReady = false;
    if (!tablesReady) {
        initTranspositionTable();
        tablesReady = true;
    }
    resetSearchState();
    // 每次搜索前以實際盤面重算，key 為絕對值，不依賴外部呼叫方逐手同步
    currentZobristKey = computeZobristKey(board);
    idxValid = true;
    rebuildBoardState(board);
    searchRoot(board, player);
    idxValid = false;

    // 沒有合法手時回傳哨兵 -1
    *bestX = rootMove >= 0 ? rootMove % BOARD_MAX : -1;
    *bestY = rootMove >= 0 ? rootMove / BOARD_MAX : -1;
}
