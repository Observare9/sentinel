# MQTT broker remediation checklist

A fresh timestamp cannot identify the publisher. Sentinel checks
sample age offline. Use this checklist to review the Mosquitto listener
that accepts sensor messages.

## Where the replay stops

Run this from the repository root.

```sh
python sentinel.py demo.csv --explain
```

At 190 seconds the [synthetic trace](demo.csv) goes offline. At 210 it
reconnects. The sample received at 211 was taken at 170, so the replay
discards it and waits until 215 for fresh data.

The trace has no client identity, TLS handshake or rejection reason. It cannot
tell you whether a broker accepted an anonymous client or why the connection
dropped.

## Four findings and retests

This lab baseline uses one Mosquitto 2.x listener, server TLS and password
authentication. These are review examples and expected results. No broker
runs during the replay.

### Sensor listener missing or on the wrong port

Use the `listener` directive to bind the lab port (8883) to the approved
interface. Point the test client at the same endpoint. Check for an unintended
plaintext listener.

**Retest.** Confirm the expected bind address and port. A trusted client should
complete TLS there. A plaintext MQTT connection must fail. Port 8883 alone
provides no encryption.

### Anonymous access allowed

Set `allow_anonymous false` for this setup. Configure a separate test identity
for each role (publisher and reader).

**Retest.** With TLS verified, compare a valid login with a connection that
omits credentials. Only the valid login should succeed. A TLS failure is
inconclusive for this check.

### Server certificate path missing

Set `certfile` under the intended listener to a PEM file containing the server
certificate and any required intermediates. Use a certificate for the hostname
the client connects to.

**Retest.** Check that the broker account can read the file. A client trusting
the lab CA should verify the chain and hostname. A client with an unrelated
trust root should reject the server.

### Server key path missing or wrong

Set `keyfile` under that same listener to the matching private key. Restrict
file access to the broker service and authorized administrators.

**Retest.** Check file access as the service account. Confirm the listener loads
the pair and completes a verified handshake. Keep key material out of test
reports.

## Check the two supporting controls

A valid login should grant only the access that identity needs.

- **Password file.** Point `password_file` at a broker-readable file managed
  with `mosquitto_passwd`. Verify that a valid lab account connects and an
  incorrect password is refused.
- **Topic permissions.** Use `acl_file` to give the publisher write access and
  the reader read access to the test topic. Verify delivery of one synthetic
  sample, then confirm a write by the reader is denied. Check the broker's
  authorization decision rather than inferring denial from silence.

## Record the retest

Work on an isolated copy. Keep the previous configuration available for
rollback. Record the broker version, the setting changed, the expected result
and the observed outcome for each check. If a known good client cannot
connect, leave the access checks open. A clean file review cannot establish
runtime behavior.

See the Mosquitto [configuration reference](https://mosquitto.org/man/mosquitto-conf-5.html)
and [authentication guide](https://mosquitto.org/documentation/authentication-methods/).
