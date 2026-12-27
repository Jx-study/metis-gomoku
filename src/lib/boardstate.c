#include "boardstate.h"
#include "zobrist.h"

FastBoard fastBoard;
bool idxValid = false;

#ifdef BOARD_STATE_CHECK
#include <assert.h>
#include <string.h>

#include "eval.h"
#include "eval_weights.h"
#include "lines.h"
#include "movegen.h"
#include "pattern.h"

// 空格的威脅類別，由四個方向的棋型計數推導
static int classFromLines(const int line[16], int player) {
    int fours = line[8] + line[10] + line[12];
    int threes = line[3] + line[9] + line[11] + line[13];
    if (line[5] > 0 || (player == 2 && line[15] > 0)) return FB_FIVE;
    if (line[4] > 0) return FB_LIVE_FOUR;
    if (fours > 0) return fours + threes >= 2 ? FB_DOUBLE_FOUR : FB_FOUR;
    return threes >= 2 ? FB_DOUBLE_THREE : FB_NONE;
}

// 白棋下在 (x, y) 後，某個方向的六格內沒有黑子且只差一子補滿
static bool isOverlineFour(int board[BOARD_MAX][BOARD_MAX], int x, int y, int dx, int dy) {
    for (int start = -5; start <= 0; start++) {
        int white = 0, black = 0;
        for (int i = start; i < start + 6; i++) {
            int nx = x + i * dx, ny = y + i * dy;
            bool inside = nx >= 0 && nx < BOARD_MAX && ny >= 0 && ny < BOARD_MAX;
            if (!inside || board[ny][nx] == 1) black++;   // 牆視同黑子
            else if (board[ny][nx] == 2) white++;
        }
        if (black == 0 && white == 4) return true;
    }
    return false;
}

// 空格組合的權重位置，沒有列出時回傳 -1
static int findCellPattern(const int code[4]) {
    uint8_t want[4];
    for (int d = 0; d < 4; d++) {
        int i = d;
        for (; i > 0 && want[i - 1] > code[d]; i--) want[i] = want[i - 1];
        want[i] = (uint8_t)code[d];
    }
    int lo = 0, hi = (int)(sizeof(cellPattern) / sizeof(cellPattern[0])) - 1;
    while (lo <= hi) {
        int mid = (lo + hi) / 2, order = memcmp(want, cellPattern[mid].code, 4);
        if (order == 0) return mid;
        if (order < 0) hi = mid - 1;
        else lo = mid + 1;
    }
    return -1;
}

// debug build 專用：fastBoard 必須等於直接讀盤面重算的結果
// 暫時關閉 idxValid，讓對照的函數直接讀盤面
static void checkBoardState(int board[BOARD_MAX][BOARD_MAX]) {
    static const int dx[] = {1, 1, 0, -1};
    static const int dy[] = {0, 1, 1, 1};
    const int last = BOARD_MAX - 1;
    bool saved = idxValid;
    idxValid = false;
    ensurePatternTable();

    const FbSet overline = fbOverlineFours(&fastBoard);
    int evalSum[2] = {0}, cellSum[2] = {0}, stones[2] = {0};
    int lineCount[2][16] = {{0}}, setCount[2][FB_CLASSES] = {{0}};
    for (int c = 0; c < FB_CELLS; c++) {
        int x = c % BOARD_MAX, y = c / BOARD_MAX, stone = board[y][x];
        assert(fastBoard.cell[c] == stone);
        assert((fastBoard.occ[y + 2] >> x & 1) == (stone != 0));
        if (stone != 0) stones[stone - 1]++;
        bool overlineFour = false;
        for (int d = 0; d < 4; d++) overlineFour |= stone == 0 && isOverlineFour(board, x, y, dx[d], dy[d]);
        assert(fbInSet(&overline, c) == overlineFour);

        for (int p = 0; p < 2; p++) {
            int cls = FB_NONE;
            if (stone != 2 - p) {   // 對手棋子處的棋型無意義
                int line[16] = {0}, codes[4];
                for (int d = 0; d < 4; d++) {
                    int code = patternTable[encodeWindow(board, x, y, dx[d], dy[d], p + 1)];
                    assert(fbGetCode(&fastBoard, c, d, p) == code);
                    codes[d] = code;
                    line[code]++;
                }
                if (stone == 0) {
                    cls = classFromLines(line, p + 1);
                    int i = findCellPattern(codes);
                    for (int side = 0; side < 2 && i >= 0; side++) cellSum[side] += cellPattern[i].weight[p][side];
                    assert(fbScore(&fastBoard, c, p + 1) == quickEvaluate(board, x, y, 0, last, 0, last, p + 1));
                    assert(fbJudge(&fastBoard, c, p + 1) == judgeMove(board, x, y, p + 1));
                } else {
                    for (int k = 0; k < 16; k++) {
                        lineCount[p][k] += line[k];
                        for (int side = 0; side < 2; side++) evalSum[side] += line[k] * countWeight[side][p][k];
                    }
                }
            }
            assert(fastBoard.cls[c][p] == cls);
            setCount[p][cls]++;
            for (int k = FB_FIVE; k < FB_CLASSES; k++) {
                assert((fastBoard.set[p][k].w[c >> 6] >> (c & 63) & 1) == (k == cls));
            }
        }
    }
    for (int p = 0; p < 2; p++) {
        assert(fastBoard.counts.stones[p] == stones[p]);
        assert(fastBoard.counts.evalSum[p] == evalSum[p]);
        assert(fastBoard.counts.cellSum[p] == cellSum[p]);
        for (int k = 0; k < 16; k++) assert(fastBoard.counts.lineCount[p][k] == (uint8_t)lineCount[p][k]);
        for (int k = 0; k < FB_CLASSES; k++) assert(fastBoard.counts.setCount[p][k] == setCount[p][k]);
        assert(fbWon(&fastBoard, p + 1) == (lineCount[p][5] > 0 || (p == 1 && lineCount[p][15] > 0)));

        // 候選依格號排列，逐格比對
        Move moves[FB_CELLS];
        int n = fbGenMoves(&fastBoard, p + 1, moves), i = 0;
        for (int c = 0; c < FB_CELLS; c++) {
            int x = c % BOARD_MAX, y = c / BOARD_MAX;
            if (board[y][x] != 0 || !hasAdjacentPiece(board, x, y)) continue;
            if (judgeMove(board, x, y, p + 1) < 1) continue;
            int score = quickEvaluate(board, x, y, 0, last, 0, last, p + 1);
            if (score == 0) continue;
            assert(i < n && moves[i].x == x && moves[i].y == y && moves[i].score == score);
            i++;
        }
        assert(i == n);
    }
    idxValid = saved;
}

// 算殺只維護部分欄位，與整盤重算的結果比對這些欄位
static void checkVcfState(int board[BOARD_MAX][BOARD_MAX]) {
    static FastBoard fresh;
    fbInit(&fresh, board);
    for (int l = 0; l < FB_LINES; l++) {
        for (int p = 0; p < 2; p++) {
            assert(fastBoard.line[l][p] == fresh.line[l][p]);
            assert(fastBoard.mask[l][p] == fresh.mask[l][p]);
        }
    }
    for (int c = 0; c < FB_CELLS; c++) {
        assert(fastBoard.cell[c] == fresh.cell[c]);
        for (int p = 0; p < 2; p++) {
            assert(fastBoard.cls[c][p] == fresh.cls[c][p]);
            // 對手棋子處的累加值無意義
            if (fresh.cell[c] != 2 - p) assert(fastBoard.acc[c][p] == fresh.acc[c][p]);
        }
    }
    for (int p = 0; p < 2; p++) {
        assert(fastBoard.counts.stones[p] == fresh.counts.stones[p]);
        assert(fastBoard.whiteFourLines[p] == fresh.whiteFourLines[p]);
        for (int k = 0; k < FB_CLASSES; k++) {
            assert(fastBoard.counts.setCount[p][k] == fresh.counts.setCount[p][k]);
            for (int i = 0; i < 4 && k != FB_NONE; i++) assert(fastBoard.set[p][k].w[i] == fresh.set[p][k].w[i]);
        }
    }
}
#endif

void rebuildBoardState(int board[BOARD_MAX][BOARD_MAX]) {
    fbInit(&fastBoard, board);
#ifdef BOARD_STATE_CHECK
    checkBoardState(board);
#endif
}

void placeStone(int board[BOARD_MAX][BOARD_MAX], int x, int y, int player) {
    board[y][x] = player;
    fbPlace(&fastBoard, y * BOARD_MAX + x, player);
#ifdef BOARD_STATE_CHECK
    checkBoardState(board);
#endif
}

void removeStone(int board[BOARD_MAX][BOARD_MAX], int x, int y) {
    board[y][x] = 0;
    fbRemove(&fastBoard, y * BOARD_MAX + x);
#ifdef BOARD_STATE_CHECK
    checkBoardState(board);
#endif
}

void playStone(int board[BOARD_MAX][BOARD_MAX], int c, int player) {
#ifdef BOARD_STATE_CHECK
    placeStone(board, c % BOARD_MAX, c / BOARD_MAX, player);
#else
    (void)board;
    fbPlace(&fastBoard, c, player);
#endif
    updateZobristKeyCell(c, player);
}

void takeBack(int board[BOARD_MAX][BOARD_MAX], int c, int player) {
#ifdef BOARD_STATE_CHECK
    removeStone(board, c % BOARD_MAX, c / BOARD_MAX);
#else
    (void)board;
    fbRemove(&fastBoard, c);
#endif
    updateZobristKeyCell(c, player);
}

void playStoneVcf(int board[BOARD_MAX][BOARD_MAX], int c, int player, FbVcfUndo *u) {
    fbPlaceVcf(&fastBoard, c, player, u);
    updateZobristKeyCell(c, player);
#ifdef BOARD_STATE_CHECK
    board[c / BOARD_MAX][c % BOARD_MAX] = player;
    checkVcfState(board);
#else
    (void)board;
#endif
}

void takeBackVcf(int board[BOARD_MAX][BOARD_MAX], int c, int player, const FbVcfUndo *u) {
    fbRemoveVcf(&fastBoard, c, player, u);
    updateZobristKeyCell(c, player);
#ifdef BOARD_STATE_CHECK
    board[c / BOARD_MAX][c % BOARD_MAX] = 0;
    checkVcfState(board);
#else
    (void)board;
#endif
}
