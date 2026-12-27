# Camera connection: Roost instead of the VicoHome cloud

For the T23ZN-Aiw4211L bird feeder camera (CG625-BD2-W5K1) on stock firmware 1.19.900.

A small program, `roost-agent`, runs on the camera next to the stock software. It

- blocks the internet for the camera, except Roost's own address;
- calls Roost every few seconds: on the home network when Roost answers there, otherwise at Roost's
  web address over HTTPS, so the camera works from any Wi-Fi it is connected to;
- uploads new recordings from the SD card and sends live video while somebody has Roost open;
- switches the light, sounds the siren and changes the camera's settings;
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

**Camera software.** When Roost comes with a newer agent, Camera Connection shows **Update camera
software**. The camera tries the new version from memory and keeps it only after it has reached Roost.
Otherwise the old version is back within about three minutes.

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

## Buttons and settings

The agent asks the stock camera program for these over two sockets that exist only inside the camera, the
way VicoHome's own remote-viewing service and maintenance tool do. No cloud is involved.

- **Light** switches the white light on for at most 10 minutes, then the camera goes back to its own night
  setting. **Alarm** plays the siren for a few seconds; it cannot be stopped early.
- **Color night** and the alarm volume count at once. The camera program reads the other settings (motion,
  recording length, cooldown, sound, mirror, charging) only when it starts, so the camera restarts by itself
  after they are saved.
- A button press the camera has not taken after 45 seconds is dropped. Settings wait until it is back.

## How it is protected

Every call and every answer carries an HMAC-SHA256 signature made with the camera's key, a time and a
random number used once. The key itself is never sent. The camera therefore takes orders and updates
only from your Roost, and Roost takes recordings only from your camera, on the home network too, where
the connection itself is not encrypted. Details are in `server/camera.py`.

## Limits

- **The second chip.** A separate Wi-Fi/battery chip has its own firmware and keeps a connection open
  while the main processor sleeps. The block does not cover that chip. Block the camera in the router
  as well: allow Roost's address and drop the rest.
- **Power.** The camera stays awake (`longlive=1`), so it needs solar or USB power.
- **Wi-Fi.** The camera joins the networks it already knows. Roost cannot give it a new one yet.
- **Not connected yet:** talking through the camera, video resolution and quality, the sleep schedule and
  charging limits. Roost says so next to these settings.

## Building the agent

    git clone --depth 1 -b v3.6.8 https://github.com/Mbed-TLS/mbedtls
    sh firmware/agent/build.sh mbedtls                     # needs clang and lld
    sudo python3 firmware/agent/test/e2e.py mbedtls        # Linux only, needs gcc, ffmpeg and openssl

Do not start the agent on a computer outside that test: it cuts the machine it runs on off the internet.
The program contains [Mbed TLS](https://github.com/Mbed-TLS/mbedtls), used under the Apache License 2.0.
