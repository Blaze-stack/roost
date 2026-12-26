# Built-in Bird ID and feeder visit log

Roost keeps its own feeder history in `roost.sqlite3` under the data directory.
It does not read or write another application's database.

## Visit log

A visit stores:

- timestamp and camera name
- snapshot path and optional clip path
- detected species and confidence
- secondary detections, as a ranked list
- manual-verified flag
- empty flag
- status: `pending`, `identified`, `verified`, or `empty`
- notes, source, and classifier backend

Visits are created when:

- `POST /api/snapshot` uploads a snapshot
- `POST /api/clip` uploads a clip
- `POST /api/events` or `POST /api/event` reports `pir`, `motion`, `pir_wake`, `bird`, or `visit`
- the optional shadow MQTT listener receives a JPEG or a visit-like JSON message

A snapshot and a clip that arrive within `bird_visit_window` seconds (default 120)
for the same camera are attached to the same visit when the earlier visit is
still missing that media.

## Classifier backends

`bird_backend: auto` selects the first backend that is both configured and
installed:

1. **ONNX** — `bird_model_path` ends in `.onnx`, and `onnxruntime`, Pillow, and
   NumPy are installed. `bird_labels_path` is a text file with one label per line.
2. **TFLite** — `bird_model_path` ends in `.tflite`, and `tflite_runtime` or
   TensorFlow Lite is installed, plus Pillow.
3. **Hugging Face** — `bird_hf_model` is set and `transformers` is installed.
   This includes iNaturalist-style image-classification checkpoints that
   `transformers` can load.
4. **SpeciesNet** — the optional `speciesnet` package is installed.
5. **OpenAI-compatible vision API** — `bird_openai_base_url` and
   `bird_openai_model` are set. The image is sent to `/chat/completions`.
6. **Pending review** — nothing above is available. The visit is still saved.

A missing library, missing weights, or a backend error does not crash the
server. The visit stays `pending` so it can be reviewed by hand.

The default container does not install model weights or ML libraries.

## Manual correction

On **Bird Visits & Species**, open a visit and:

- save a corrected species
- verify the current species
- mark the visit empty, which removes it from species counts

The same change is `PATCH /api/birds/visits/<id>`:

```json
{"species": "Northern Cardinal", "verified": true, "notes": "male at the tray"}
```

```json
{"empty": true}
```

`GET /api/birds/summary` returns today's species counts, a 7-day leaderboard,
and an all-time leaderboard. `GET /api/birds/species` returns observed species
plus common feeder-bird suggestions for the correction box.

`POST /api/birds/identify` runs the classifier on an uploaded image and returns
the result without creating a visit.

## Confidence and confirming in bulk

A guess below the confidence threshold (0.50 by default) is not logged as a
species. The visit stays Unidentified and the guess is offered as a suggestion.
Automatic confirmation of very confident birds is off until you turn it on under
Dataset & Model.

In the Review Queue, **Confirm several at once** confirms every visit of one
species at or above the confidence you pick. Undo is offered until you close it.

## Shadow listener

`shadow_mqtt_enabled` is false by default. When enabled, Roost subscribes to
`shadow_mqtt_topic` and only reads messages. It does not publish to that topic
and does not change any other MQTT bridge.
