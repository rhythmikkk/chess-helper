"""Maia3-5M policy only, adapted from CSSLab/maia3 (AGPL-3.0).
CPU implementation for the standalone build, no Python pickle or Torch at runtime.
"""
import numpy as np
import chess


def gelu(x):
    # Abramowitz & Stegun 7.1.26, erf approximation.
    z = abs(x) * np.float32(0.70710678)
    t = 1 / (1 + 0.3275911 * z)
    poly = ((((1.061405429*t - 1.453152027)*t + 1.421413741)*t - .284496736)*t + .254829592)*t
    return .5 * x * (1 + np.sign(x) * (1 - poly * np.exp(-z*z)))


def softmax(x):
    z = np.exp(x - x.max(axis=-1, keepdims=True))
    return z / z.sum(axis=-1, keepdims=True)


def norm(x, w, name, rms=False):
    if not rms:
        x = x - x.mean(axis=-1, keepdims=True)
    eps = np.finfo(np.float32).eps if rms else 1e-5
    x = x / np.sqrt((x*x).mean(axis=-1, keepdims=True) + eps)
    return x * w[name+'.weight'] + (0 if rms else w[name+'.bias'])


def linear(x, w, name):
    return x @ w[name+'.weight'].T + w.get(name+'.bias', 0)


def index(move, turn):
    flip = 0 if turn else 56
    a, b = move.from_square ^ flip, move.to_square ^ flip
    if move.promotion:
        return 4096 + 32*(a % 8) + 4*(b % 8) + 'qrbn'.index(chess.piece_symbol(move.promotion))
    return 64*a + b


class Maia:
    def __init__(self, path):
        with np.load(path, allow_pickle=False) as archive:
            self.w = dict(archive)

    def policy(self, board, elo):
        w = self.w
        b = board if board.turn else board.mirror()
        tokens = np.zeros((64, 12), dtype=np.float32)
        for pos, piece in b.piece_map().items():
            tokens[pos, piece.piece_type-1 + (0 if piece.color else 6)] = 1
        # Same as the reference UCI engine given a single FEN, no prior moves.
        alpha = min(5000, max(0, elo)) / 5000
        e = alpha*w['elo_embedding_low.weight'] + (1-alpha)*w['elo_embedding_high.weight']
        x = linear(np.concatenate([np.tile(tokens, (1, 8)), np.tile(e, (64, 2))], 1),
                   w, 'token_projection')
        for i in range(8):
            layer = f'transformer.layers.{i}.'
            a = layer + 'self_attn.'
            y = norm(gelu(linear(x.mean(0), w, a+'sm2')), w, a+'ln1')
            y = norm(gelu(linear(y, w, a+'sm3')), w, a+'ln2')
            bias = (y.reshape(8, 64) @ w['gab_shared_weight'].T).reshape(8, 64, 64)
            qkv = x @ w[a+'mha.in_proj_weight'].T
            q,k,v = qkv.reshape(64, 3, 8, 32).transpose(1, 2, 0, 3)
            attn = softmax((q @ k.transpose(0, 2, 1)) / 32**.5 + bias)
            out = (attn @ v).transpose(1, 0, 2).reshape(64, 256)
            x = norm(x + linear(out, w, a+'mha.out_proj'), w, layer+'norm1', True)
            ff = linear(gelu(linear(x, w, layer+'linear1')), w, layer+'linear2')
            x = norm(x + ff, w, layer+'norm2', True)
        x = norm(x, w, 'transformer.norm')
        dst = linear(x, w, 'proj_sq_to')
        base = linear(x, w, 'proj_sq_from') @ dst.T / 16
        promo = base[48:56, 56:64, None] + linear(dst[56:], w, 'promo_bias_proj')*16
        return np.concatenate([base.flatten(), promo.flatten()])

    def predict(self, board, elo, count):
        moves = list(board.legal_moves)
        if not moves:
            return []
        logits = self.policy(board, elo)
        p = softmax(logits[[index(m, board.turn) for m in moves]])
        return [(moves[i], float(p[i])) for i in np.argsort(-p)[:count]]
