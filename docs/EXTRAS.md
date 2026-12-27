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

Refills, cleanings and notes, and which birds came while which seed was out. For the weather, choose a town. Roost asks
[Open-Meteo](https://open-meteo.com/) (weather data CC BY 4.0) once an hour and sends it the position rounded to about a
kilometer. It compares only whole hours at a time of day when birds come at all.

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
