"""Operator-side known-good 2048 rules (Claude lane, LAB). Never shown to the model.

Used only as the positive witness: `--worker reference` fills every hole from this file, which proves the spec is
satisfiable, its examples are right, and the harness works on this machine, before any model time is spent.
"""


def parse_board(text):
    rows = text.split(';')
    if len(rows) != 4:
        raise ValueError('board must have 4 rows')
    board = []
    for row in rows:
        cells = row.split(',')
        if len(cells) != 4:
            raise ValueError('each row must have 4 tiles')
        line = []
        for cell in cells:
            try:
                v = int(cell)
            except ValueError:
                raise ValueError('tiles must be whole numbers') from None
            if v != 0 and (v < 2 or v & (v - 1)):
                raise ValueError('tiles must be 0 or a power of two from 2 up')
            line.append(v)
        board.append(line)
    return board


def merge_line(line):
    tiles = [v for v in line if v != 0]
    out, score, i = [], 0, 0
    while i < len(tiles):
        if i + 1 < len(tiles) and tiles[i] == tiles[i + 1]:
            out.append(tiles[i] * 2)
            score += tiles[i] * 2
            i += 2
        else:
            out.append(tiles[i])
            i += 1
    return (out + [0] * (4 - len(out)), score)


def move(board, direction):
    if direction not in ('L', 'R', 'U', 'D'):
        raise ValueError('direction must be L, R, U or D')
    new = [[0] * 4 for _ in range(4)]
    score = 0
    for k in range(4):
        if direction in ('L', 'R'):
            line = list(board[k])
        else:
            line = [board[r][k] for r in range(4)]
        if direction in ('R', 'D'):
            line.reverse()
        merged, s = merge_line(line)
        score += s
        if direction in ('R', 'D'):
            merged.reverse()
        for j in range(4):
            if direction in ('L', 'R'):
                new[k][j] = merged[j]
            else:
                new[j][k] = merged[j]
    return (new, score, new != [list(r) for r in board])


def can_move(board):
    for r in range(4):
        for c in range(4):
            if board[r][c] == 0:
                return True
            if c < 3 and board[r][c] == board[r][c + 1]:
                return True
            if r < 3 and board[r][c] == board[r + 1][c]:
                return True
    return False


def empty_cells(board):
    return [(r, c) for r in range(4) for c in range(4) if board[r][c] == 0]


def place_tile(board, cell, value):
    r, c = cell
    if value not in (2, 4):
        raise ValueError('a new tile is 2 or 4')
    if board[r][c] != 0:
        raise ValueError('that cell is not empty')
    new = [list(row) for row in board]
    new[r][c] = value
    return new


def has_won(board, target=2048):
    return any(v >= target for row in board for v in row)


def run_replay(board, moves):
    if any(m not in ('L', 'R', 'U', 'D') for m in moves):
        raise ValueError('moves must contain only L, R, U and D')
    total = 0
    for m in moves:
        new, s, changed = move(board, m)
        if changed:
            board = new
            total += s
    return ([list(r) for r in board], total)
