# HomePod Playback

Know when your HomePods are playing music in Home Assistant, including when
they are set up as a stereo pair.

HomePod Playback adds a **Playing** binary sensor for each HomePod or pair you
choose. Use it in dashboards and automations—for example, to keep motion lighting
from interrupting a room while music is playing.

It observes the playback status your HomePods advertise on the local network.
There is no Apple account sign-in or speaker pairing, and you can keep using
Apple Music, AirPlay and your existing playback controls.

**Beta:** tested with one stereo pair. Other HomePod models and software versions
still need testing. See the [compatibility and test results](DEVELOPMENT.md#test-matrix)
for the sources and scenarios checked so far.

## Requirements

- Home Assistant **2026.10 or later**.
- HomePods reachable through Bonjour/mDNS from Home Assistant. If they are on a
  different VLAN, your network must forward the discovery traffic.
- Both members of a stereo pair online during setup, with the pair already
  configured in Apple Home.

## Install

Repository URL:

```text
https://github.com/philmale/homepod-playback
```

### Home Assistant Marketplace

For Home Assistant 2026.11 and later:

1. Open **Settings → Marketplace**.
2. Select **Add from link** and paste the repository URL above.
3. Connect GitHub if prompted, then add the repository as an **Integration**.
4. Open **HomePod Playback**, install it, and restart Home Assistant.
5. Continue with [Set up your sensors](#set-up-your-sensors) below.

To receive beta releases, enable the repository's **Pre-release** switch.
See [Marketplace prerelease instructions](https://www.home-assistant.io/integrations/marketplace#keeping-installations-up-to-date).

### HACS

1. Open HACS and choose **Custom repositories** from its menu.
2. Add the repository URL above with type **Integration**.
3. Find **HomePod Playback**, download it, and restart Home Assistant.

Enable beta releases for this repository if the version you want is not listed.
Then continue with sensor setup below.

### Manual installation

Download a release and copy its `custom_components/homepod_playback` directory
into the `custom_components` directory in your Home Assistant configuration.
The result should be `config/custom_components/homepod_playback/manifest.json`.
Restart Home Assistant, then set up your sensors.

## Set up your sensors

1. Open **Settings → Devices & services → Add integration**.
2. Search for **HomePod Playback**. Allow about five seconds for discovery.
3. Choose an individual HomePod or an entry marked **(stereo pair)**.
4. Optionally enter a name, then submit. Leaving it blank uses the discovered name.
5. Assign the device to a room if you wish.

Open the new device to find its **Playing** sensor. Start and pause music to
check that it changes between on and off.

Add the integration again to monitor another HomePod or pair. The same target
cannot be added twice. You can monitor a stereo pair and its individual speakers
separately if that is useful to your automations.

Use the entry's **Reconfigure** action to choose another target or update its
membership after splitting, rebuilding or replacing a pair. Changing a speaker's
name or IP address does not require setup again.

## Understand the sensor

| State | Meaning |
| --- | --- |
| **On** | The selected HomePod reports playback, or either member of the selected pair does. |
| **Off** | Every selected speaker has a current report showing that playback is stopped. |
| **Unknown** | Some speaker data is present, but there is not enough valid information to confirm on or off. |
| **Unavailable** | No selected speakers have current reports. |

For example, with music stopped, unplugging one member of a stereo pair leads
to unknown; unplugging both leads to unavailable. If the remaining member
reports playback, the pair's sensor stays on.

Playback changes are detected from network announcements. After a power cut
or network loss, the last status can remain for up to **3 minutes 20 seconds**
before expiring. This is not an instant power or connectivity detector.

The sensor reports advertised playback status. It does not measure volume or
confirm audible sound. Siri music, spoken responses, timers and other audio
can behave differently; consult the [test results](DEVELOPMENT.md#test-matrix)
and check the sources you use.

Playback controls, song information and artwork are outside this integration's
scope. Existing Home Assistant media-player integrations can continue to provide
those features independently.

## Use it in an automation

For example, add this template condition to a motion-lighting automation to let
it run when music is not reported as playing. Replace the entity ID with your
own Playing sensor:

```yaml
condition: template
value_template: "{{ not is_state('binary_sensor.den_playing', 'on') }}"
```

This example permits lighting when the sensor is off, unknown or unavailable.
If your automation needs confirmed stopped playback, use a state condition
requiring **off** instead. The integration does not change your automations.

## Troubleshooting and support

**No HomePods found:** check that both speakers are online and Home Assistant can
receive Bonjour/mDNS traffic from them. Check multicast forwarding if you use
separate VLANs. Cancel setup and retry after fixing connectivity.

**Stereo pair missing:** check that both members are available and shown as a
stereo pair in Apple Home, then retry discovery. A temporary multi-room playback
group is not a stereo pair.

**Unknown or unavailable:** use the state table above to distinguish incomplete
pair data from no current data. Allow for the expiry period after a disconnection.
If you have rebuilt the pair, use **Reconfigure** to select it again.

**Unexpected playback state:** note which app or audio source you used, the
actions you took and what the sensor showed. Reproduce the issue with that source.

If you need help, [open an issue](https://github.com/philmale/homepod-playback/issues).
Include your Home Assistant and integration versions, HomePod model and software
version, and steps to reproduce. Use **Download diagnostics** from the integration
entry's menu and attach the file after reviewing it. The integration's data omits
speaker names and identifiers; Home Assistant also adds its own system metadata.

## Update or remove

Install updates through Marketplace or HACS, then restart Home Assistant.
For a manual installation, replace the integration directory with the new release
and restart. Your configured sensors are retained across an update.

To remove a sensor, delete its integration entry under **Settings → Devices &
services**. This removes its device and sensor and stops that entry's observer.

To uninstall completely, remove all HomePod Playback entries first, uninstall
the package through Marketplace or HACS, then restart Home Assistant. For a manual
installation, remove `custom_components/homepod_playback` after deleting the entries.
Your Apple Home pairing, music and speaker settings are unaffected.

## Contributing

See the [development guide](DEVELOPMENT.md) for the implementation, local test
commands and validation matrix. Reports from other HomePod models and software
versions are welcome.

[MIT licensed](LICENSE). HomePod and AirPlay are Apple trademarks. This project is
independent of Apple and is not affiliated with Home Assistant or HACS.
