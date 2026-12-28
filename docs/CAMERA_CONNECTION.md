# Camera connection: Roost instead of the VicoHome cloud

For the T23ZN-Aiw4211L bird feeder camera (CG625-BD2-W5K1) on stock firmware 1.19.900.

A small program, `roost-agent`, runs on the camera next to the stock software. It

- blocks the internet for the camera, except Roost's own address;
- calls Roost every few seconds: on the home network when Roost answers there, otherwise at Roost's
  web address over HTTPS, so the camera works from any Wi-Fi it is connected to;
- uploads new recordings from the SD card, tells Roost when the motion sensor sees something, and shows
  Roost what else is on the card;
- sends live video with sound after somebody presses **Connect**, and plays what they say;
- lets the camera sleep while nobody needs it, and has Roost wake it;
- switches the light, sounds the siren, changes the camera's settings and reads the battery;
- restarts the camera and installs updates when an admin asks for it in Roost.

Nothing has to be flashed. The stock firmware runs `debug.sh` from the SD card at every start.

## Set it up

1. In Roost, open **User > Remote Access**, enter your tunnel address and a password, and turn it on.
   Without this Roost refuses the camera when it calls from outside.
2. Open **Camera Settings > Camera Connection**. Enter Roost's home address and web address, then
   **Save and download SD card files**.
3. Format a microSD card as FAT32 and copy what is inside the zip file to its top level.
4. Switch the camera off, put the card in and switch it on. It appears in Roost after a minute or two.

If it does not, look at these files on the card: `roost/install-log.txt` (missing means the camera
never ran `debug.sh`), `roost/status.txt` (why it cannot reach Roost, in plain words) and
`roost/report.txt` (processes and routes).

The zip file holds the camera's private key. If the card is lost, use **Make a new key**.

### Cloudflare

- An Access policy on the hostname would stop the camera. Add a bypass for the path `/api/camera/`;
  Roost checks the camera's signature on every call there.
- The camera speaks TLS 1.2. Leave the zone's **Minimum TLS Version** at 1.2 or lower.
- It trusts the certificate authorities Cloudflare uses for visitors (Let's Encrypt, Google, SSL.com,
  Sectigo). A custom certificate from someone else needs a rebuilt agent.

## Updates

**Camera software.** When Roost comes with a newer agent, the camera gets it with one of its next calls. If you
switch that off in Camera Connection, an **Update camera software** button appears there instead. The camera tries the new version from memory and keeps it only after it has reached Roost.
Otherwise the old version is back within about three minutes, and that version is not tried again by itself.

**Firmware.** Not needed, but handy: with a Roost firmware the camera no longer depends on the card or its
settings to start Roost. **User > Firmware** in Roost

- builds one from your own stock `.fw` file, for use from anywhere or on the home network only;
- keeps your files, the stock one too, so you can go back to it;
- sends one to the camera over the signed connection and shows how far it is.

The camera needs its SD card for this. Roost refuses files for other cameras, damaged files and files that
would overwrite every partition. The camera checks the file again, hands it to the stock updater and moves
it out of the way afterwards, because the stock updater would install it again at every start. An update
counts as installed only when the camera comes back and reports the new firmware. There is no way back if a
firmware update fails while nobody can get to the camera, so do the first one at home.

A build only changes the `/system` partition: it adds Roost and leaves every stock file as it was. **Also
remove VicoHome's addresses** changes one of them, the camera program: its cloud names, stored cloud
addresses and fallback DNS servers then lead nowhere, even if the internet block were ever off. Try it only
after a normal build has proven itself. `tools/build_roost_fw.py` does the same from the command line.

A built firmware holds the camera's key. Do not share it. After **Make a new key**, build again.

## Its own video server is closed

The stock camera serves its video as `rtsp://<camera>/MainStream` to anyone on the same Wi-Fi, without a
password. The agent reads it inside the camera and closes it for everybody else, by refusing all of the network
but the router and Roost. **Camera Connection** has a box to open it again, for example for another recorder.
It is also open when **Live Video** holds an `rtsp://` address, because Roost then fetches the video itself,
and while the camera has lost Roost.

## Live video, sound and talking

Nothing is sent until somebody presses **Connect**. It ends with the x on the picture, when the page is
closed or hidden for a minute, and after ten minutes, so a forgotten tab does not empty the battery.

The camera's own video server has no sound. The agent takes the sound (AAC, 16 kHz) from the memory the
stock program shares with VicoHome's viewer and sends it along. Roost does not re-encode either one. The
page plays them about a second behind; `/hls/index.m3u8` serves iPhones and other players. A browser that
cannot play the camera's video format, usually H.265, shows a still picture every two seconds, with sound
where it can.

**Hold to talk** needs a page opened at an `https://` address, because browsers only give the microphone to
those. The camera plays the words a second or two later.

## Motion and recordings

Motion wakes the camera, and its own program records to the SD card, starting with the first moments. The
agent uploads that recording as soon as it is complete. The name says when it was made, so one that arrives
late still gets the right time.

The camera does not record by itself while it is already awake, for example during live video, or without a
card. The agent asks the Wi-Fi chip's service about the motion sensor every second and passes it on. Roost
then asks for live video and records it itself, for as long as **Motion Detection** says, at most once per
**Rest after a recording**, also while **Show live video** is off.

While the camera records a wake-up by itself, Roost leaves it alone: recording to the card and sending live
video at the same time right after a start has made it start over, which ruins the recording. The camera's
program does not record every time: it rests after a recording for as long as you set, and checks whether something really moved.
Roost records instead when no recording has begun on the card after eight seconds. A recording that was cut
short cannot be played by anything, and is left out.

The motion sensor is switched on by the camera's own program at start, but only when its stored settings say
so. The agent switches it on again 40 seconds after a start, and every five minutes while nothing moves.

## The SD card

**Library > Look at the SD card** lists every recording and picture on the card, new and old. The list and
the small pictures are kept in Roost. A recording is fetched from the camera when it is opened, and can be
downloaded or added to the library. Nothing on the card is changed or deleted. Looking wakes the camera.

## More than one camera

**+** on the Home page adds a camera. Each has its own key, SD card files, settings, live video and sleep,
and a name that can be changed. They share the library and the notification settings. Recordings of the other
cameras have the camera's id in front of the name. The Home Assistant integration covers the first camera.

## Sleep

The camera's main processor uses most of the power, so it is off while nobody needs it. Its Wi-Fi chip is a
second, small computer that stays on. As delivered it keeps a web socket open to VicoHome, which wakes the
camera through it. The agent gives the chip Roost's address instead: `ws://<Roost at home>/roost-wake` on
the port after Roost's normal one (8788), or `wss://<web address>/roost-wake` when the camera is on another
network. That also closes the one way VicoHome had left to reach the camera.

The chip keeps all traffic from the address and port it was given for itself, so the agent never uses the same
one. That is why Roost has a second port at home, which answers nothing else. When the web address has several
IP addresses, the agent takes the lowest and the chip the highest; when it has one, the chip uses port 8443.

- **What wakes it:** motion, its button, **Connect**, or a button in Roost. Roost says `WAKE_UP` to the chip,
  the camera starts, calls in and does what was asked. Expect several seconds.
- **When it sleeps:** 45 seconds after the last thing it was needed for, once new recordings are uploaded. After motion
  it sleeps about 5 seconds after its recording has arrived.
- **The first time is a test.** Roost lets it sleep, wakes it after 15 seconds, and only carries on if that
  worked. If it did not, the camera stays awake from then on and Power Settings says why.
- **It cannot get lost.** The switch is flipped in memory only, so after every start the camera is awake and
  within reach until the agent says otherwise. A timer starts it after six hours at the latest (ten minutes
  during the test). If Roost cannot be reached after a start, it goes back to sleep after five minutes and
  tries again half an hour later.
- **On another network** it is tested again, because the chip has to find Roost a different way there.

- **Behind Cloudflare nothing can wake it from outside.** The chip has room for 256 bytes of the answer to its
  web socket, and Cloudflare sends about 700, so it can never connect. Roost sees which kind of connection it
  is and does not let the chip try. The camera then sleeps without a connection: motion and its button wake it
  as before, and a timer wakes it every 15 minutes (two minutes the first time, as a test) to see whether
  something is waiting. **Connect** starts at the next of these. At home, or through a tunnel with short
  answers, waking works as described above.
- **A camera on another router than Roost** can be given a direct way. Forward ports 8787 and 8788 to Roost on the
  router in between, limited to the camera's address, and enter that router's address on the camera's Wi-Fi under
  **Camera Connection > Direct address**. The camera learns it with its next call, keeps it in
  `/config/roost/home`, and uses the web address as before whenever it does not answer. Recordings and live
  video then take the short way too.

**Camera Settings > Power Settings** has the choice: always, only in certain hours, or never.

The chip's program is encrypted, so how it wants the address written and its login answered is not known for
certain. Roost tries the likely ways one after the other and remembers what works (`server/wake.py`).

## Buttons and settings

The agent asks the stock camera program for these over two sockets that exist only inside the camera, the
way VicoHome's own remote-viewing service and maintenance tool do. No cloud is involved.

- **Light** switches the white light on for at most 10 minutes, then the camera goes back to its own night
  setting. **Alarm** plays the siren for a few seconds; it cannot be stopped early.
- **Color night** and the alarm volume count at once. The camera program reads the other settings (motion,
  recording length, cooldown, sound, mirror, charging) only when it starts, so the camera restarts by itself
  after they are saved.
- A button press the camera has not taken after 45 seconds, or 75 if it has to wake up first, is dropped.
  Settings wait until it is back.
- The battery level and whether it is charging come from the camera with every call. The level is the camera's
  own estimate: it is smoothed, and starts over at some restarts, so it can fall from 40% to 1% and climb back
  while the battery stays the same. The voltage next to it is measured. The camera switches off below 3.2 V.
- Every start is noted with its reason, as the Wi-Fi chip gives it, and with what the camera was doing before.
  For that the agent keeps one line in `roost/last.txt` on the card.

## How it is protected

Every call and every answer carries an HMAC-SHA256 signature made with the camera's key, a time and a
random number used once. The key itself is never sent. The camera therefore takes orders and updates
only from your Roost, and Roost takes recordings only from your camera, on the home network too, where
the connection itself is not encrypted. Details are in `server/camera.py`.

## Limits

- **The second chip.** The Wi-Fi chip has its own firmware, and the agent's internet block does not cover it.
  It only knows the address it is given, which is Roost's now. To be certain, block the camera in the router
  as well: allow Roost's address and drop the rest.
- **Tied to firmware 1.19.900.** The battery level and sleep come from fixed places in that version of the
  camera program. The agent checks them first, and leaves both alone in any other version.
- **Wi-Fi.** The camera joins the networks it already knows. Roost cannot give it a new one yet.
- **Decided by the camera:** recording resolution, night vision sensitivity and the charging mode and limits.
  Its program ignores them or leaves them to the charger. Roost says so next to these settings.

## Building the agent

    git clone --depth 1 -b v3.6.8 https://github.com/Mbed-TLS/mbedtls
    sh firmware/agent/build.sh mbedtls                     # needs clang and lld
    sudo python3 firmware/agent/test/e2e.py mbedtls        # Linux only, needs gcc, ffmpeg and openssl

Do not start the agent on a computer outside that test: it cuts the machine it runs on off the internet.
The program contains [Mbed TLS](https://github.com/Mbed-TLS/mbedtls), used under the Apache License 2.0.
