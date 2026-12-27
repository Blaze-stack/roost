"""Pluggable local bird species classifier for Roost.

Backends, tried when configured and installed:
  - onnx: an image-classification ONNX model plus a labels file
  - tflite: a TFLite image-classification model plus a labels file
  - huggingface: a transformers image-classification model, including
    iNaturalist-style checkpoints when transformers can load them
  - speciesnet: the optional SpeciesNet package, if installed
  - openai: an OpenAI-compatible vision chat endpoint
  - roost: the classifier that comes with Roost (bird_look.py). It needs only NumPy
  - pending: no model is available; visits stay in pending review

Missing libraries, missing weights, and backend errors never raise out of
identify(). The visit is stored as pending review instead.
"""
from __future__ import annotations

import base64
import importlib
import io
import json
import os
import urllib.request
from pathlib import Path

import bird_look


def _load_labels(path: str) -> list[str]:
    if not path or not Path(path).is_file():
        return []
    labels = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "," in line and line.split(",", 1)[0].strip().isdigit():
            line = line.split(",", 1)[1].strip()
        labels.append(line)
    return labels


def _softmax(values: list[float]) -> list[float]:
    if not values:
        return []
    peak = max(values)
    exps = [pow(2.718281828, v - peak) for v in values]
    total = sum(exps) or 1.0
    return [v / total for v in exps]


def _top(labels: list[str], scores: list[float], k: int = 3) -> list[dict]:
    order = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:k]
    out = []
    for i in order:
        name = labels[i] if i < len(labels) else "class_%d" % i
        out.append({"species": name, "confidence": round(float(scores[i]), 4)})
    return out


def _image_tensor(image_bytes: bytes, size: int = 224):
    from PIL import Image
    import numpy as np

    img = Image.open(io.BytesIO(image_bytes)).convert("RGB").resize((size, size))
    arr = np.asarray(img).astype("float32") / 255.0
    mean = np.array([0.485, 0.456, 0.406], dtype="float32")
    std = np.array([0.229, 0.224, 0.225], dtype="float32")
    arr = (arr - mean) / std
    return arr.transpose(2, 0, 1)[None, ...]


class BirdIdentifier:
    def __init__(self, cfg: dict | None = None):
        self.cfg = cfg or {}
        self._hf = None
        self._onnx = None
        self._tflite = None
        self._own = bird_look.Looker(str(self.cfg.get("timezone") or ""))

    def requested_backend(self) -> str:
        return str(self.cfg.get("bird_backend") or os.environ.get("ROOST_BIRD_BACKEND") or "auto").strip().lower()

    def status(self) -> dict:
        available = self.available_backends()
        active = self.active_backend()
        return {
            "requested": self.requested_backend(),
            "active": active,
            "available": available,
            "mode": "pending-review" if active == "pending" else "classify",
            "supports": ["onnx", "tflite", "huggingface", "speciesnet", "openai", "roost", "pending"],
            "note": (
                "No classifier weights are installed. Visits are saved for manual review."
                if active == "pending"
                else "Using the %s backend." % active
            ),
        }

    def available_backends(self) -> list[str]:
        found = []
        if self._onnx_ready():
            found.append("onnx")
        if self._tflite_ready():
            found.append("tflite")
        if self._hf_ready():
            found.append("huggingface")
        if self._speciesnet_ready():
            found.append("speciesnet")
        if self._openai_ready():
            found.append("openai")
        if bird_look.available():
            found.append("roost")
        found.append("pending")
        return found

    def active_backend(self) -> str:
        requested = self.requested_backend()
        available = self.available_backends()
        if requested in ("", "auto"):
            for name in ("onnx", "tflite", "huggingface", "speciesnet", "openai", "roost"):
                if name in available:
                    return name
            return "pending"
        if requested == "pending":
            return "pending"
        if requested in available:
            return requested
        return "pending"

    def _model_path(self) -> str:
        return str(self.cfg.get("bird_model_path") or "")

    def _labels_path(self) -> str:
        return str(self.cfg.get("bird_labels_path") or "")

    def _onnx_ready(self) -> bool:
        path = self._model_path()
        if not path or not Path(path).is_file() or not path.lower().endswith(".onnx"):
            return False
        try:
            importlib.import_module("onnxruntime")
            importlib.import_module("PIL")
            importlib.import_module("numpy")
            return True
        except Exception:
            return False

    def _tflite_ready(self) -> bool:
        path = self._model_path()
        if not path or not Path(path).is_file() or not path.lower().endswith(".tflite"):
            return False
        for mod in ("tflite_runtime.interpreter", "tensorflow.lite"):
            try:
                importlib.import_module(mod)
                importlib.import_module("PIL")
                return True
            except Exception:
                continue
        return False

    def _hf_ready(self) -> bool:
        model = str(self.cfg.get("bird_hf_model") or "")
        if not model:
            return False
        try:
            importlib.import_module("transformers")
            return True
        except Exception:
            return False

    def _speciesnet_ready(self) -> bool:
        try:
            importlib.import_module("speciesnet")
            return True
        except Exception:
            return False

    def _openai_ready(self) -> bool:
        return bool(self.cfg.get("bird_openai_base_url") and self.cfg.get("bird_openai_model"))

    def identify(self, image_bytes: bytes | None) -> dict:
        backend = self.active_backend()
        if not image_bytes:
            return self._pending(backend, "no image")
        if backend == "roost":
            return self._look(lambda: (self._own.picture(image_bytes), {}))
        try:
            if backend == "onnx":
                return self._identify_onnx(image_bytes)
            if backend == "tflite":
                return self._identify_tflite(image_bytes)
            if backend == "huggingface":
                return self._identify_hf(image_bytes)
            if backend == "speciesnet":
                return self._identify_speciesnet(image_bytes)
            if backend == "openai":
                return self._identify_openai(image_bytes)
        except Exception as exc:
            return self._pending(backend, "%s: %s" % (type(exc).__name__, exc))
        return self._pending("pending", "no classifier configured")

    def looks_at_recordings(self) -> bool:
        return self.active_backend() == "roost"

    def identify_recording(self, path: Path, still: Path | None, known: set | None = None) -> dict:
        """Look at a whole recording, and save the frame that shows the visitor best."""
        return self._look(lambda: self._own.study(path, still, known))

    def sight(self, path: Path):
        """What the network sees in a recording, for learning from it. None when it cannot be looked at."""
        try:
            return self._own.sight(path)
        except Exception as exc:
            print(f"roost: learning from {path.name}: {exc!r}", flush=True)
            return None

    def _look(self, look) -> dict:
        try:
            ranked, seen = look()
        except Exception as exc:
            return self._pending("roost", "%s: %s" % (type(exc).__name__, exc))
        return {**(self._result("roost", ranked) if ranked else self._pending("roost", "no bird found")), **seen}

    def _pending(self, backend: str, reason: str) -> dict:
        return {
            "species": None,
            "confidence": None,
            "detections": [],
            "status": "pending",
            "backend": backend or "pending",
            "reason": reason,
        }

    def _result(self, backend: str, ranked: list[dict]) -> dict:
        if not ranked:
            return self._pending(backend, "classifier returned no labels")
        best = ranked[0]
        species = str(best.get("species") or "").strip() or None
        if not species:
            return self._pending(backend, "empty label")
        return {
            "species": species,
            "confidence": best.get("confidence"),
            "detections": ranked,
            "status": "identified",
            "backend": backend,
            "reason": "",
        }

    def _identify_onnx(self, image_bytes: bytes) -> dict:
        import numpy as np
        import onnxruntime as ort

        if self._onnx is None:
            self._onnx = ort.InferenceSession(self._model_path(), providers=["CPUExecutionProvider"])
        session = self._onnx
        inp = session.get_inputs()[0]
        size = 224
        shape = list(inp.shape)
        for dim in shape:
            if isinstance(dim, int) and dim >= 32:
                size = dim
                break
        tensor = _image_tensor(image_bytes, size=size)
        if len(shape) == 4 and shape[1] not in (1, 3) and shape[-1] in (1, 3):
            tensor = np.transpose(tensor, (0, 2, 3, 1))
        outputs = session.run(None, {inp.name: tensor.astype("float32")})
        scores = np.asarray(outputs[0]).reshape(-1).astype("float64").tolist()
        if scores and (min(scores) < 0 or abs(sum(scores) - 1.0) > 0.05):
            scores = _softmax(scores)
        labels = _load_labels(self._labels_path())
        return self._result("onnx", _top(labels, scores))

    def _identify_tflite(self, image_bytes: bytes) -> dict:
        import numpy as np

        try:
            from tflite_runtime.interpreter import Interpreter
        except Exception:
            from tensorflow.lite import Interpreter

        if self._tflite is None:
            interpreter = Interpreter(model_path=self._model_path())
            interpreter.allocate_tensors()
            self._tflite = interpreter
        interpreter = self._tflite
        inp = interpreter.get_input_details()[0]
        out = interpreter.get_output_details()[0]
        shape = list(inp["shape"])
        size = 224
        if len(shape) == 4:
            size = int(shape[1] if shape[1] >= 32 else shape[2])
        tensor = _image_tensor(image_bytes, size=size)
        if len(shape) == 4 and int(shape[-1]) in (1, 3) and int(shape[1]) not in (1, 3):
            tensor = np.transpose(tensor, (0, 2, 3, 1))
        interpreter.set_tensor(inp["index"], tensor.astype(inp["dtype"]))
        interpreter.invoke()
        scores = np.asarray(interpreter.get_tensor(out["index"])).reshape(-1).astype("float64").tolist()
        if scores and (min(scores) < 0 or abs(sum(scores) - 1.0) > 0.05):
            scores = _softmax(scores)
        labels = _load_labels(self._labels_path())
        return self._result("tflite", _top(labels, scores))

    def _identify_hf(self, image_bytes: bytes) -> dict:
        from PIL import Image
        from transformers import pipeline

        if self._hf is None:
            self._hf = pipeline("image-classification", model=str(self.cfg.get("bird_hf_model")))
        img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        preds = self._hf(img, top_k=3)
        ranked = []
        for pred in preds or []:
            ranked.append({
                "species": str(pred.get("label") or "").replace("_", " "),
                "confidence": round(float(pred.get("score") or 0), 4),
            })
        return self._result("huggingface", ranked)

    def _identify_speciesnet(self, image_bytes: bytes) -> dict:
        import tempfile

        speciesnet = importlib.import_module("speciesnet")
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as handle:
            handle.write(image_bytes)
            tmp = handle.name
        try:
            runner = None
            for attr in ("SpeciesNet", "Classifier"):
                if hasattr(speciesnet, attr):
                    runner = getattr(speciesnet, attr)
                    break
            if runner is None:
                return self._pending("speciesnet", "speciesnet package has no known entry point")
            model = runner()
            if hasattr(model, "predict"):
                raw = model.predict(tmp)
            elif hasattr(model, "classify"):
                raw = model.classify(tmp)
            else:
                return self._pending("speciesnet", "speciesnet entry point cannot classify")
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        return self._result("speciesnet", _speciesnet_ranked(raw))

    def _identify_openai(self, image_bytes: bytes) -> dict:
        base = str(self.cfg.get("bird_openai_base_url") or "").rstrip("/")
        model = str(self.cfg.get("bird_openai_model") or "")
        key = str(self.cfg.get("bird_openai_api_key") or "")
        b64 = base64.b64encode(image_bytes).decode("ascii")
        prompt = (
            "Identify the bird species in this feeder-camera image. "
            "Reply with JSON only: "
            '{"species":"Common name","confidence":0.0,'
            '"others":[{"species":"Other common name","confidence":0.0}]}. '
            'If there is no bird, use {"species":null,"confidence":0,"others":[]}.'
        )
        payload = {
            "model": model,
            "messages": [{
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}},
                ],
            }],
            "temperature": 0,
        }
        req = urllib.request.Request(
            base + "/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        if key:
            req.add_header("Authorization", "Bearer " + key)
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        text = body["choices"][0]["message"]["content"]
        if isinstance(text, list):
            text = "".join(part.get("text", "") for part in text if isinstance(part, dict))
        text = str(text).strip()
        fence = chr(96) * 3
        if text.startswith(fence):
            text = text.strip(chr(96))
            if text.startswith("json"):
                text = text[4:]
        start = text.find("{")
        end = text.rfind("}")
        parsed = json.loads(text[start:end + 1])
        species = parsed.get("species")
        if not species:
            return self._pending("openai", "no bird")
        ranked = [{"species": str(species), "confidence": _as_float(parsed.get("confidence"))}]
        for other in parsed.get("others") or []:
            if isinstance(other, dict) and other.get("species"):
                ranked.append({
                    "species": str(other["species"]),
                    "confidence": _as_float(other.get("confidence")),
                })
        return self._result("openai", ranked)


def _as_float(value):
    try:
        return round(float(value), 4)
    except Exception:
        return None


def _speciesnet_ranked(raw) -> list[dict]:
    if isinstance(raw, dict):
        if "predictions" in raw and isinstance(raw["predictions"], list) and raw["predictions"]:
            raw = raw["predictions"][0]
        label = raw.get("species") or raw.get("prediction") or raw.get("label")
        conf = raw.get("confidence") or raw.get("score") or raw.get("prediction_score")
        if isinstance(label, str) and ";" in label:
            label = label.split(";")[-1]
        if label:
            return [{"species": str(label), "confidence": _as_float(conf)}]
    if isinstance(raw, list) and raw:
        return _speciesnet_ranked(raw[0])
    return []
