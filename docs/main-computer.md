# Reach it from your main computer

The agent's Mac sits on a shelf. You'll want to get to it without fetching it: to fix something, clear a login page, or hand over tools you already use. [Tailscale](https://tailscale.com) makes your devices act as if they're on the same Wi-Fi, wherever they are. Nothing is opened to the internet.

It's free for personal, non-commercial use, with as many of your own devices as you like ([plans](https://tailscale.com/pricing)).

**You don't need this for WhatsApp.** The agent works without it.

## Set it up

**1. Install Tailscale** on the agent's Mac, your main Mac and your phone, and sign in with the same account on each. On Macs, use [the download from their site](https://tailscale.com/download/mac), which is the version Tailscale recommends. In its settings, turn on starting at login.

**2. Stop the agent's Mac from being signed out.** Devices have to sign in again every 180 days. In [Tailscale's Machines page](https://login.tailscale.com/admin/machines), open the menu next to the agent's Mac and choose **Disable key expiry**. While you're there, give it an easy name, like `old-macbook`.

**3. Let your main Mac in.** On the agent's Mac: System Settings > General > Sharing, and turn on **Remote Login** and **Screen Sharing**. Click the ⓘ beside each and set **Allow access for** to only your own user.

**4. Make a key,** so you don't type a password each time. On your main Mac, with your own username and name in place of `sam` and `old-macbook`:

```bash
ssh-keygen -t ed25519 -f ~/.ssh/agent-mac
ssh-copy-id -i ~/.ssh/agent-mac.pub sam@old-macbook
```

It asks for a passphrase. Choose one, because this key opens the Mac that holds your WhatsApp. Your main Mac remembers it after the first time.

Then add this to the file `~/.ssh/config`:

```
Host agent-mac
  HostName old-macbook
  User sam
  IdentityFile ~/.ssh/agent-mac
  IdentitiesOnly yes
  AddKeysToAgent yes
  UseKeychain yes
```

Try it:

```bash
ssh agent-mac 'cd ~/wazir && ./kit doctor'
```

Once that works, turn off passwords for remote sign-in, so a guessed one is no use. On the agent's Mac:

```bash
echo "PasswordAuthentication no
KbdInteractiveAuthentication no" | sudo tee /etc/ssh/sshd_config.d/010-keys-only.conf
```

Keep a window signed in while you try `ssh agent-mac` from a second one. To undo it, delete that file.

## Let your main Claude look after it

This is the part that pays off. Open Claude Code on your main Mac and paste:

```
Wazir, my WhatsApp assistant, runs on another Mac. You can reach it with `ssh agent-mac`.
Read ~/wazir/AGENTS.md there, especially "From the owner's main computer".
Check that it's healthy, and fix anything you can.
```

Now when the agent is stuck, you tell your main Claude, and it reads the logs and repairs it. You can also ask it to [bring over your skills and tools](skills.md).

## See its screen

Some things need the real screen: a website login, the WhatsApp code, a password box. In Finder on your main Mac, choose Go > Connect to Server and type `vnc://old-macbook`. On a phone, any VNC app works with the same name.

## Keep it one way

Your main computer should be able to reach the agent. The agent shouldn't be able to reach your main computer, because it reads emails and web pages from strangers.

- Don't put the agent Mac's key on your main Mac, and leave **Remote Login** off on your main Mac.
- To enforce it, open [Access controls](https://login.tailscale.com/admin/acls/file) in Tailscale and use this policy with your own email:

```json
{
  "tagOwners": { "tag:agent": ["you@example.com"] },
  "grants": [
    { "src": ["autogroup:member"], "dst": ["autogroup:self"], "ip": ["*"] },
    { "src": ["autogroup:member"], "dst": ["tag:agent"], "ip": ["*"] }
  ]
}
```

Then on the Machines page, open the agent Mac's menu, choose **Edit tags**, and add `tag:agent`. Your devices can now reach each other and the agent. The agent can't start a connection to any of them. This replaces your whole policy, so if you already have one, add these lines to it instead.

## If the check says you're signed out

macOS locks saved passwords for anyone connecting remotely. `./kit doctor` works around that, but running `claude` yourself over `ssh` will say you're not logged in when you are. Trust the doctor.
