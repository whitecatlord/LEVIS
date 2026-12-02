

# ---- deterministic glue (harness-side: Claude lane, not operator-reviewed; never model-written). Randomness, input and output live only here,
# so every hole stays a pure function a small model can write and the gate can check exactly.

def spawn(board, rng):
    cells = empty_cells(board)
    if not cells:
        return board
    cell = cells[rng.randrange(len(cells))]
    return place_tile(board, cell, 4 if rng.random() < 0.1 else 2)


def new_game(rng):
    board = [[0] * 4 for _ in range(4)]
    return spawn(spawn(board, rng), rng)


def render(board, score):
    lines = [f'Score: {score}']
    for row in board:
        lines.append(' '.join(f'{v:>5}' if v else '    .' for v in row))
    return '\n'.join(lines)


KEYS = {'a': 'L', 'd': 'R', 'w': 'U', 's': 'D'}


def play(seed=None, read=input, write=print, target=2048):
    rng = random.Random(seed)
    board, score = new_game(rng), 0
    while True:
        write(render(board, score))
        if has_won(board, target):
            write('You win!')
            return score
        if not can_move(board):
            write('No moves left. Game over.')
            return score
        try:
            key = read('Move with w a s d, q to quit: ').strip().lower()[:1]
        except EOFError:
            return score
        if key == 'q':
            return score
        if key not in KEYS:
            write('Use w, a, s or d (q quits).')
            continue
        board2, gained, changed = move(board, KEYS[key])
        if changed:
            board, score = spawn(board2, rng), score + gained


if __name__ == '__main__':
    play()
