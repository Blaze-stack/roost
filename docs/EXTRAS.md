# Extras

What Roost talks to outside your network is only what you set up here: webhooks you enter, the weather once you choose
a town, and GitHub for updates, which you can turn off.

## Alerts and webhooks

Notification Settings decides which birds are worth an alert, and when it should be quiet. A low battery and a camera
that has gone come through at any time. Each webhook picks its own events:

| Format | What it sends |
| --- | --- |
| Discord, Slack | A message with the bird's name. Discord gets the picture too |
| ntfy | A push message with the picture. The address is `https://ntfy.sh/your-topic` or your own server |
| JSON | `event`, `title`, `message`, `species`, `count`, `also`, `confidence`, `camera`, `time`, `visit_id` |

With a secret, JSON carries `X-Roost-Signature: sha256=<HMAC-SHA256 of the body>`. Most of an address is hidden once it
is saved, because it often holds a key.

## Importing recordings

Library > Import recordings takes them from the SD card in the camera, or from files on your computer (put the card
into a reader and choose its folder). Roost skips what it has, takes the time from the file, names the birds and puts
the visits into Review > Imported. Taking recordings through the camera keeps it awake and uses its battery.

## Recap and timelapse

Birds > Settings has the hour of the recap and how many recordings it may use. It needs three visits that day. The
timelapse has one picture a day from the hour you choose, taken from what the camera recorded around then.

## Garden

**Seed.** Every camera has its own feeder. Note each refill with the kind of seed and how much was left, or press "It ran
empty". Kinds of feed are a list of your own: add mixes, remove what you never use.

Roost counts the birds from one refill to the next. If 40 birds ate half a fill, a full one feeds about 80. It averages
the last six fills with the same seed, or with any seed while that one is new. From then on it shows what is left and how
many days that is at the pace of the last three days. You can also enter the number yourself. It counts only birds
the camera has seen, so it is an estimate: rain, spilled seed and squirrels are not in it. A refill for which you choose
"I don't know" is not used.

It can only count the birds it gets to see. With a longer rest after each recording those are fewer, so after changing
that setting, the number needs a refill or two to be right again.

You get an alert when a feeder is down to the level you choose (20% at first), once per fill, between 7 AM and 9 PM.
There is a second sign that needs no numbers: when far fewer birds come than usual since the last refill.

**Weather.** Choose a town. Roost asks [Open-Meteo](https://open-meteo.com/) (weather data CC BY 4.0) once an hour and
sends it the position rounded to about a kilometer. It compares only whole hours at a time of day when birds come at all.

## Rest after a recording

Camera Settings > Power Settings. While birds keep coming, each of them wakes the camera again as soon as it sleeps, and
the battery pays for some 20 seconds every time. With a rest, its Wi-Fi chip ignores the motion sensor until the time is
over. The camera itself stays off and nothing has to start in between. Connect and the button wake it as always. The
battery planner makes the rest longer while the battery is low.

## Sleep hours

Camera Settings > Power Settings. In these hours the camera's motion sensor is off and nothing wakes it: use fixed times, or
from dusk to dawn, which is 20 minutes after sunset until 20 minutes before sunrise in the town chosen under Garden. It
looks in every three hours for a few seconds, in case you changed something. With "Connect may still wake it", its Wi-Fi
chip stays connected. If Roost cannot be reached in the morning, the camera switches its motion sensor on by itself.

## Status light

Camera Settings > Indicator Light Settings. VicoHome's program has a switch for it that only its cloud could set. Roost
does the same in the camera's memory after every start, so nothing is written to its flash. For a second at the start the
light may still be on.

## Birds you know

Two healthy cardinals look the same, to people and to Roost. A bird with a lasting mark can be told apart: a white
feather, a bald patch, a band on its leg, a damaged beak. Open a visit, press **I know this bird**, tap the mark and give
the bird a name.

Roost then looks through the latest 80 recordings of that kind of bird, and at every new one, for a spot that looks the
same. It never decides by itself. It asks under Birds > Known Birds, with both pictures side by side. Every yes shows it
the mark from one more side, every no makes it stricter. The bird's page says how often it was right, and tells you when
too many other birds look the same at the spot you picked. It then does not ask at all.

What does not work: a crest, which goes up and down with the bird's mood, wet feathers, and marks that are only in some
light. Birds grow new feathers about once a year, so a mark in them can be gone after that. Tap it anew then. A mark on
the left side is not seen while the bird shows its right side, so Roost misses some visits. You can add those yourself:
open the visit, press **I know this bird** and pick its name.

Looking at one recording takes the server a few seconds. It keeps up to about 100 MB for each kind of bird that you know
one of.

## Squirrel alarm

The bird classifier has never seen a squirrel, but it sees that two of them look alike. Label a visit **Squirrel** (or
Chipmunk, Raccoon, Cat, Rat, Mouse, Opossum, Deer, Rabbit, Bear, Dog) under Review. From then on Roost compares every
new visit with the ones that were labelled. A few labels at different times of day make it much better, and correcting
a mistake teaches it too. Animals are not in the life list.

The same helps with birds. When the classifier is not sure, and the visits that look most like the new one were all
confirmed as one kind, Roost takes that name. So confirming and correcting visits under Review makes it better at the
birds of your garden, seen from where your camera is.

The light or the alarm goes on some 20 seconds after the animal has come, because the recording has to arrive first.

## Battery planner

Camera Settings > Power shows how much the camera uses and for how long the battery lasts at that rate. The planner
can record less often while the battery is low, and goes back to your settings when it has recovered.

**Solar panel.** The camera reports the voltage at its charging socket, so a cable there looks the same as the panel.
From 4.2 volts it can charge. While it does, the charging chip holds the panel at about 4.5 volts and takes what the sun
gives, so the voltage does not say how much that is. The planner's trend from day to day does. Camera Health, Power
Settings, MQTT (`solar`, `solar_state`, `solar_voltage`) and the Home Assistant integration show it.

## The page to share

Share > Public page with today's birds. Its address has a random part. Search engines are told to stay away, and a new
address makes the old one useless. It shows pictures, names, counts, and the times and the recap if you want.

## Updates

User > Updates. Roost asks GitHub for the latest release. A release has one file for the server, `roost-server-<version>.zip`.
Roost compares it with the checksum GitHub gives, checks every file in it, backs up the database, and starts it from the
data folder. If the new version ends twice within its first 90 seconds, the one before is started again. Some versions
need a new Docker image, and then Roost says so. Rebuilding the image with a newer version always wins.

For a repository of your own, set `ROOST_UPDATE_REPO=owner/name`, and `ROOST_UPDATE_TOKEN` if it is private.
To make a release: raise `SERVER_VERSION` in `server/ha_api.py`, run `python3 tools/make_release.py`, and attach the
file to a release with the tag `v<version>`.
