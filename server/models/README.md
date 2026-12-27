# Bird classifier

- `birds.tflite`, `birds.txt`: MobileNetV2 for 964 bird species, trained by Google on iNaturalist photos.
  Unchanged from https://github.com/google-coral/test_data (`mobilenet_v2_1.0_224_inat_bird_quant.tflite`,
  `inat_bird_labels.txt`), Apache License 2.0: https://www.apache.org/licenses/LICENSE-2.0
- `north-america.txt`: which of them to expect at a feeder in North America. Made for Roost.

`bird_net.py` runs it, `bird_look.py` finds the bird in a recording.

The picture for its test, `server/tests/data/chickadee.jpg`, is `bird.bmp` from the same place.
