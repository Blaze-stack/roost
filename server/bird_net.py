"""The bird classifier that comes with Roost, run with nothing but NumPy.

models/birds.tflite is Google's MobileNetV2 trained on 964 bird species from iNaturalist
(github.com/google-coral/test_data, Apache License 2.0). TensorFlow Lite is a large dependency for one
small network of six kinds of layers, so this reads the file and does the arithmetic itself.
"""
from __future__ import annotations

import struct
import threading
from pathlib import Path

import numpy as np

SIZE = 224
ADD, POOL, CONV, DEPTHWISE, DENSE, SOFTMAX = 0, 1, 3, 4, 9, 25


class BirdNet:
    def __init__(self, path: Path):
        self.lock = threading.Lock()
        self._read(Path(path).read_bytes())

    # ---- the file: a FlatBuffer ---------------------------------------------------

    def _read(self, b: bytes) -> None:
        def num(kind, p):
            return struct.unpack_from("<" + kind, b, p)[0]

        def field(table, i):
            v = table - num("i", table)
            at = num("H", v + 4 + 2 * i) if 4 + 2 * i < num("H", v) else 0
            return table + at if at else 0

        def value(table, i, kind, default=0):
            p = field(table, i)
            return num(kind, p) if p else default

        def ref(p):
            return p + num("I", p)

        def items(table, i, step=4):
            p = field(table, i)
            return [ref(p) + 4 + step * k for k in range(num("I", ref(p)))] if p else []

        def raw(table, i):
            p = field(table, i)
            return b[ref(p) + 4: ref(p) + 4 + num("I", ref(p))] if p else b""

        model = ref(0)
        kinds = [max(value(ref(p), 0, "b"), value(ref(p), 3, "i")) for p in items(model, 1)]
        buffers = [ref(p) for p in items(model, 4)]
        graph = ref(items(model, 2)[0])
        tensors = [ref(p) for p in items(graph, 0)]

        def quant(t):
            q = field(t, 4)
            q = ref(q)
            scale = np.array([num("f", p) for p in items(q, 2)], np.float32)
            zero = np.array([num("q", p) for p in items(q, 3, 8)], np.float32)
            return scale, zero if len(zero) else np.zeros(1, np.float32)

        def weights(i):
            t = tensors[i]
            shape = [num("i", p) for p in items(t, 0)]
            data = np.frombuffer(raw(buffers[value(t, 2, "I")], 0), np.int32 if value(t, 1, "b") == 2 else np.uint8).reshape(shape)
            scale, zero = quant(t)
            return (data.astype(np.float32) - zero[0]) * scale[0]

        def limits(i):
            scale, zero = quant(tensors[i])
            return float(scale[0]), float(zero[0])

        self.first = num("i", items(graph, 1)[0])
        self.last = num("i", items(graph, 2)[0])
        self.input = limits(self.first)
        self.steps = []
        for p in items(graph, 3):
            op = ref(p)
            kind = kinds[value(op, 0, "I")]
            ins, out = [num("i", q) for q in items(op, 1)], num("i", items(op, 2)[0])
            if kind not in (ADD, POOL, CONV, DEPTHWISE, DENSE, SOFTMAX):
                raise ValueError(f"layer {kind} is not supported")
            more = {}
            if kind in (CONV, DEPTHWISE):
                options = ref(field(op, 4))
                more = {"w": weights(ins[1]), "b": weights(ins[2]), "stride": value(options, 1, "i", 1)}
                if value(options, 0, "b"):
                    raise ValueError("only SAME padding is supported")
            elif kind == DENSE:
                more = {"w": weights(ins[1]), "b": weights(ins[2])}
            self.steps.append((kind, ins, out, limits(out), more))

    # ---- the arithmetic --------------------------------------------------------------

    @staticmethod
    def _pad(x, k, stride, fill=0.0):
        """What TensorFlow calls SAME."""
        n = x.shape[1]
        total = max((-(-n // stride) - 1) * stride + k - n, 0)
        lo = total // 2
        return np.pad(x, ((0, 0), (lo, total - lo), (lo, total - lo), (0, 0)), constant_values=fill) if total else x

    def map(self, image: np.ndarray, layers: tuple[int, ...]) -> list[np.ndarray]:
        """What the network sees at every place of a picture of any size: after the given layers, rows x columns x channels.

        The numbers are 0 to 255, as the network keeps them. See known.py."""
        use = {i: n for n, (_, ins, *_) in enumerate(self.steps) for i in ins}
        scale, zero = self.input
        have, out = {self.first: (image[None].astype(np.float32) - zero) * scale}, []
        with self.lock:
            for n, (kind, ins, to, (scale, zero), more) in enumerate(self.steps[:max(layers) + 1]):
                x = have[ins[0]]
                if kind == ADD:
                    y = x + have[ins[1]]
                elif kind in (CONV, DEPTHWISE):
                    w, stride = more["w"], more["stride"]
                    k = w.shape[1]
                    sides = [max((-(-m // stride) - 1) * stride + k - m, 0) for m in x.shape[1:3]]
                    x = np.pad(x, ((0, 0), *((t // 2, t - t // 2) for t in sides), (0, 0)))
                    a, b = ((m - k) // stride + 1 for m in x.shape[1:3])
                    parts = [(i, j, x[:, i:i + (a - 1) * stride + 1:stride, j:j + (b - 1) * stride + 1:stride]) for i in range(k) for j in range(k)]
                    y = sum(part * w[0, i, j] if kind == DEPTHWISE else part @ w[:, i, j].T for i, j, part in parts) + more["b"]
                else:
                    raise ValueError("that layer has no places")
                kept = np.clip(np.rint(y / scale + zero), 0, 255)
                have[to] = (kept - zero) * scale
                if n in layers:
                    out.append(kept[0].astype(np.uint8))
                for i in [i for i in have if use.get(i, 1 << 30) <= n]:
                    del have[i]
        return out

    def scores(self, images: np.ndarray) -> np.ndarray:
        """images: N x 224 x 224 x 3, RGB, 0-255. Returns N x 965 probabilities."""
        return self.look(images)[0]

    def look(self, images: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """The probabilities, and what the network saw before it put a name to it: N x 1280 numbers."""
        saw = None
        scale, zero = self.input
        have = {self.first: (images.astype(np.float32) - zero) * scale}
        with self.lock:
            for kind, ins, out, (scale, zero), more in self.steps:
                x = have[ins[0]]
                if kind == ADD:
                    y = x + have[ins[1]]
                elif kind == POOL:
                    y = saw = x.mean((1, 2), keepdims=True)
                elif kind == DENSE:
                    y = x.reshape(len(x), -1) @ more["w"].T + more["b"]
                elif kind == SOFTMAX:
                    e = np.exp(x - x.max(-1, keepdims=True))
                    have[out] = e / e.sum(-1, keepdims=True)
                    continue
                else:
                    w, stride = more["w"], more["stride"]
                    k = w.shape[1]
                    x = self._pad(x, k, stride)
                    m = (x.shape[1] - k) // stride + 1
                    if kind == DEPTHWISE:
                        y = np.zeros((len(x), m, m, w.shape[3]), np.float32)
                        for i in range(k):
                            for j in range(k):
                                y += x[:, i:i + (m - 1) * stride + 1:stride, j:j + (m - 1) * stride + 1:stride] * w[0, i, j]
                    elif k == 1:
                        y = x[:, ::stride, ::stride] @ w[:, 0, 0].T
                    else:
                        y = np.zeros((len(x), m, m, w.shape[0]), np.float32)
                        for i in range(k):
                            for j in range(k):
                                y += x[:, i:i + (m - 1) * stride + 1:stride, j:j + (m - 1) * stride + 1:stride] @ w[:, i, j].T
                    y += more["b"]
                # The limits of the 8-bit numbers are part of the network: they are its activation functions.
                have[out] = (np.clip(np.rint(y / scale + zero), 0, 255) - zero) * scale
        return have[self.last], saw.reshape(len(images), -1)
