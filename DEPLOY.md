# Running AgriBench 24/7 on a cloud VM

The farm has to run all the time, because a game day is thirty real
minutes and the agent visits in gaps of a couple of hours. The server
itself is almost nothing: **standard library only, no pip install at
all.** pygame is for the admin window and pillow is for the sprite
tools, both imported lazily, and neither is reached by
`python run.py server`.

**Section 1 is the only part that depends on who you rent the machine
from.** Pick GCP or Oracle there and the rest of this file is the same
either way, which is also why moving between them later is an afternoon
rather than a migration: the whole farm is `runs/` plus a `git clone`.

```
your laptop ──Tailscale──▶ VM ──▶ mcp/bridge.py :8900 ──▶ run.py server :8731 ──▶ world
   agent                          localhost              localhost
```

Nothing is published to the internet. The farm and the bridge both listen
on localhost and Tailscale carries the tailnet to them, so there is no
public port, no domain, no certificate and no bearer token that can leak.
If you would rather publish it, use
[deploy/nginx.conf.example](deploy/nginx.conf.example) and read the warning in
it first.

## 1. The VM

Pick one. The rest of this file does not care which.

| | Cost | Good for |
|---|---|---|
| **GCP, on the $300 trial credit** | $0 for 90 days, then ~$4-11 a month | a research run of a month or two, starting now |
| **Oracle Always Free** | $0 indefinitely | leaving it up with no end date |

**Do not pick by which sounds cheaper.** For a two month run the whole
bill is small either way, and the credit is far larger than this needs:
an e2-small costs about $34 of the $300 for two months, and the most
expensive figure quoted anywhere for an e2-micro still only reaches $78.
Pick by how long you want it up.

### 1a. GCP, on the trial credit

Because the credit is 4 to 40 times more than this needs, **take an
e2-small rather than an e2-micro.** Not for the RAM, which the farm does
not need, but because it takes you out of the free tier's rules
entirely: any region, any disk type, nothing to check for eligibility,
and no reason to think about the IPv4 charge. The free tier is a
constraint you are paying nothing to avoid.

```bash
gcloud compute instances create agribench \
  --project=YOUR_PROJECT \
  --zone=us-central1-a \
  --machine-type=e2-small \
  --image-family=debian-12 --image-project=debian-cloud \
  --boot-disk-size=30GB
```

No firewall rule: nothing listens publicly, so there is nothing to open.

Three things about the trial:

- **90 days or $300, whichever comes first.** Two months fits both.
- **When it ends the VM stops**, and is deleted after a grace period. Back
  up `runs/` before then. That directory *is* the farm.
- Google does not charge you when the credit runs out. Upgrading to a
  paid account is a decision you make, not a default.

Then `gcloud compute ssh agribench --zone=us-central1-a` and go to
section 2.

### 1b. Oracle Always Free

Read [the idle rule](#the-oracle-idle-rule) at the bottom of this file
first — it is the one thing that will lose you a run, and it does not
apply to GCP.

Two shapes are Always Free. Take the AMD one.

| | |
|---|---|
| **VM.Standard.E2.1.Micro** | x86, 1/8 OCPU, 1 GB RAM, two of them. Always available. |
| **VM.Standard.A1.Flex** | Arm, up to 2 OCPU and 12 GB between all your instances. Notoriously hard to get: "Out of host capacity" is the normal answer. |

The AMD micro is plenty — zero dependencies, a few MB of state, and a
replay fast enough that resuming a three year run is instant. Taking it
also avoids the Arm allowance, which Oracle **halved in 2026** from 4
OCPU and 24 GB to 2 and 12, with accounts over the new limit shut down
until they resize. Many guides still quote the old numbers.

If you do get an A1, the code runs on `aarch64` unchanged — it is pure
Python with no wheels to build. That is worth something on Arm.

In the console: **Compute → Instances → Create**, then

- **Image:** Ubuntu 22.04 or Oracle Linux 9, either is fine
- **Shape:** VM.Standard.E2.1.Micro, marked *Always Free eligible*
- **Boot volume:** 50 GB is free and generous; the free allowance is
  200 GB of block storage across at most two volumes
- **Networking:** assign a public IPv4. It costs nothing here, and the VM
  needs outbound internet for `apt` and `git`.
- **Ingress:** nothing. Leave the default security list alone — nothing
  listens publicly, so there is nothing to open.

Add your SSH key, create, then:

```bash
ssh ubuntu@<the public ip>
```

Ubuntu images ship an `iptables` ruleset that drops most inbound traffic
regardless of the security list. Leave it. Tailscale does not need a
hole punched in it.

## 2. Tailscale

```bash
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up --ssh
```

Install it on your laptop too and sign in to the same tailnet. From then
on the box resolves by name over MagicDNS and nothing on the internet can
reach it. Leave the public IP where it is: the VM still needs outbound
internet for `apt` and `git`, and removing it means a NAT gateway, which
costs more than the address does.

## 3. The code, the keys and the services

One script does all three, and running it again after a `git pull` is
safe: it leaves existing keys alone and restarts the services on the new
code.

```bash
sudo apt-get update && sudo apt-get install -y git
git clone --depth 1 https://github.com/MorningStarTM/AgriBench.git
cd AgriBench
sudo sh deploy/bootstrap.sh
```

It creates the service user, copies the code to `/opt/agribench`,
generates the two key files, **plays a game year headless as a smoke
test**, then installs and starts both units. The smoke test is there so a
mistake surfaces before anything is a service: if `run.py headless` fails,
the server would have failed too, and finding out here is cheaper than
finding out from `journalctl`.

It prints the agent key at the end. That is the one you give your MCP
client; the admin key stays on the box.

No `pip install` anywhere. The server is standard library only.

Sections 4 and 5 explain what the script did, for when you need to change
it. Skip to section 6 if it worked.

## 4. The keys, explained

The config ships with the strings `agent-key` and `admin-key`. They are
fine on a laptop. `serve()` resolves real ones before it opens a socket:
the environment wins, anything you set by hand is left alone, and
otherwise a random pair is generated and kept in `runs/keys.json` so a
reboot does not lock your bridge out.

`deploy/bootstrap.sh` does this. By hand it is:

```bash
sudo mkdir -p /etc/agribench
python3 -c "import secrets; print('AGRIBENCH_AGENT_KEY=agent-'+secrets.token_urlsafe(24))" \
  | sudo tee /etc/agribench/farm.env
python3 -c "import secrets; print('AGRIBENCH_ADMIN_KEY=admin-'+secrets.token_urlsafe(24))" \
  | sudo tee -a /etc/agribench/farm.env
sudo chmod 600 /etc/agribench/farm.env
```

The bridge gets a file of its own holding **only the agent key**, because
the bridge must never be able to approve a loan:

```bash
sudo grep AGRIBENCH_AGENT_KEY /etc/agribench/farm.env \
  | sudo tee /etc/agribench/agent.env
sudo chmod 600 /etc/agribench/agent.env
sudo chown root:agribench /etc/agribench/*.env
```

That split is the whole reason there are two keys. An agent that can
approve its own borrowing is not being tested on anything.

## 5. The services, explained

`deploy/bootstrap.sh` has already installed and started both units, so
there is nothing to do here unless you skipped it. The units themselves
are [deploy/agribench.service](deploy/agribench.service) and
[deploy/agribench-mcp.service](deploy/agribench-mcp.service), with the
reasoning in their comments. On Oracle, add the tournament unit from
[the idle rule](#the-oracle-idle-rule) as well.

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now agribench agribench-mcp
sudo systemctl status agribench
journalctl -u agribench -n 20
```

The farm must come up first: the bridge fetches its tool list at startup
and exits if it cannot reach the farm. That is deliberate, so a broken
deploy fails at boot rather than at an agent's first move, and
`Restart=on-failure` turns the race at boot into a retry.

## 6. Reaching it from your laptop

The bridge stays on localhost and Tailscale proxies the tailnet to it:

```bash
sudo tailscale serve --bg --https=443 localhost:8900
tailscale serve status
```

Your MCP client then points at `https://agribench.<your-tailnet>.ts.net/mcp`.
Or skip the proxy and forward the port over SSH when you only want to
look:

```bash
ssh agribench -L 8900:localhost:8900
```

For the admin window, forward the farm instead and run the window on your
own machine — it needs pygame, which is why it does not belong on the VM:

```bash
ssh agribench -L 8731:localhost:8731
python run.py admin http://127.0.0.1:8731
```

## 7. What to watch

| | |
|---|---|
| `journalctl -u agribench -f` | the server's own output |
| `curl localhost:8900/health` | is the bridge up |
| `python3 run.py report 7` | the three journals as a report |
| `runs/run_7.jsonl` | the run log, which is also the save file |
| `runs/server_state.json` | the tick to resume from |

**`runs/` is the farm.** The world is rebuilt by replaying the log, so
losing that directory loses the run even though the save file survives.
It is the one thing worth a snapshot. The unit already lists it under
`ReadWritePaths`.

Growth is slow: an active agent writes a few megabytes a year, because
each decision record carries the observation it was looking at. 50 GB
needs no log rotation. Traffic is slower still — about 22 KB a visit
measured, so a dozen visits a day is roughly 8 MB a month against
Oracle's 10 TB.

## A restart loses no game time

Stopping the server pauses the world and saves it; starting it replays
the log and carries on from the same tick. An outage is not a punishment
for the agent, which matters because the agent is not there to see it.

Worth knowing about that path: the replay reproduces a run exactly when
the log's actions line up with the advance boundaries, and can drift
otherwise, because `World.advance(n)` runs the ovens, then the vehicle,
then the farmer, so a large step interleaves them differently from
several small ones. The server ticks in small continuous batches, so this
is a real edge on resume rather than a theoretical one. It is not fixed:
the fix is a fixed internal sub-step in `advance`, which would move the
balance numbers.

## The Oracle idle rule

**Oracle only. GCP does not reclaim idle VMs, so skip all of this if
you took the trial credit.**

Oracle reclaims an Always Free instance that looks unused. Reports put
the test at the **95th percentile of CPU and network utilisation staying
under 20% across 7 days**, with memory counted too on the Arm shapes.

**AgriBench fails that test comfortably.** One tick every 7.5 seconds of
arithmetic is nothing, and the traffic is a measured 22 KB a visit. Left
alone, this farm is exactly the profile the rule is written to catch, and
you would come back to a reclaimed VM and a dead run.

**The fix costs nothing: give the box real work.** The rule triggers on
CPU staying low, so the answer is to stop being idle. The project already
has work worth doing. `run.py bots` plays the baseline strategies over
many seeds, which is the tool for tuning the economy and the thing you
would otherwise run by hand, so a unit that loops it keeps the machine
well above the threshold and produces balancing data rather than burning
cycles for show:

```ini
# /etc/systemd/system/agribench-bots.service
[Unit]
Description=AgriBench baseline tournament, continuous
After=agribench.service

[Service]
Type=simple
User=agribench
WorkingDirectory=/opt/agribench
Nice=10
ExecStart=/bin/sh -c 'while :; do python3 run.py bots 20 1 \
    >> /opt/agribench/runs/tournament.log 2>&1; done'
Restart=always

[Install]
WantedBy=multi-user.target
```

`Nice=10` so it always yields to the farm. On a 1/8 OCPU shape a round of
20 seeds takes a few minutes, so the log is a running record of whether
any one strategy has started sweeping the board — which is the thing that
would mean the economy needs tuning.

Upgrading the account to Pay As You Go also stops the rule applying, and
the Always Free resources stay free afterwards. It is not needed, it
wants a card on the account, and the point of choosing Oracle was that it
costs nothing. The tournament is enough.

Once the box is up, confirm it is actually busy. Oracle looks at the 95th
percentile over a week, so one glance is not proof, but near-zero here
means the rule will fire:

```bash
systemctl status agribench-bots
top -bn1 | head -5
```

## Figures worth re-checking

Free tiers and prices change, and third-party guides lag badly. Before
relying on any number here, read the provider:
[Google's free tier features](https://cloud.google.com/free/docs/free-cloud-features)
and
[Oracle's Always Free documentation](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm).

Two warnings from having looked. Published figures for an e2-micro in
`us-central1` range from $6.11 to $33.98 a month across sources that all
claim to quote Google, and nothing explains the gap. And Oracle halved
the Arm allowance in 2026 without announcing it, with its own support
giving inconsistent answers on whether the new limit reaches Pay As You
Go accounts. The arithmetic in section 1 is deliberately quoted as a
range for that reason: the conclusion holds at either end, which is the
only reason it is safe to act on.
