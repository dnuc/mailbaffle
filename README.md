# MailBaffle

English | [Deutsch](README.de.md)

Web app for alias addresses on your own catch-all domain: a separate address for every service, such as `otto.x2uy@example.com`, created and copied with one click.

- **Block with one click:** If an alias starts receiving spam, block it. The app adds the address to the filter at your mail provider via ManageSieve, tested with mailbox.org.
- **Temporary aliases:** Addresses for 7, 30 or 90 days. After that the app blocks them on its own.
- **Bitwarden:** gets a new alias right when you create a login. To Bitwarden, the app looks like a self-hosted SimpleLogin.
- **iPhone shortcut and bookmarklet:** an alias for the website you are currently on.
- **Overview:** search, notes and CSV export.

The app does not process any mail: the catch-all at your mail provider does that, even when the server is off. It runs as a Docker container, for example on a NAS, and only needs the Python standard library.

**The user interface is in German only.** This page gives the German labels in quotation marks where you need them.

![List of aliases, with a new address taking shape at the top as you type](bilder/liste.png)

<details>
<summary>More screenshots: connections and iPhone in dark mode</summary>

![The “Verbindungen” (connections) page with mail provider, Bitwarden, iPhone shortcut and bookmarklet](bilder/verbindungen.png)

<img src="bilder/iphone.png" width="320" alt="MailBaffle on the iPhone in dark mode">

</details>

## Requirements

- Docker on a device in your home network.
- Your own domain with a catch-all, at any provider. That is enough to create and manage aliases.
- For blocking with one click, a mailbox with ManageSieve access. This was developed and tested with mailbox.org. Other providers can be set with `SIEVE_HOST` but are untested. Without access, the app shows you the Sieve rule to add yourself.

## Setup

1. Create a folder for the app, containing `app` (the six files from this repo) and an empty folder `data`. If you clone the repo, you only need to add `data`.
2. In `docker-compose.yml`, set `ALIAS_DOMAIN`, `APP_PASSWORD` and `PROTECTED`.
3. Start it:
   - **Command line:** `docker compose up -d` in this folder.
   - **Portainer:** create a new stack, paste `docker-compose.yml` and, under “Environment variables”, set `APP_DIR` to the full path of the folder. On a Synology NAS that is for example `/volume1/docker/mailbaffle`.
4. Open `http://<server-ip>:8095`. Recommended, and required for Bitwarden and the iPhone shortcut: point a name such as `mailbaffle.example.com` with HTTPS to port 8095 in your reverse proxy.

The app is meant for your home network or VPN. Do not expose it to the internet.

Write a `$` in a password as `$$` in the stack, otherwise the password arrives altered.

## Security

- **HTTPS is recommended, but not required in your own network.** Over `http://<server-ip>:8095`, only someone already in the same network could listen in. The Bitwarden connection and the iPhone shortcut can only be set up over HTTPS. To close the path without HTTPS when the reverse proxy runs on the same device, use `127.0.0.1:8095:8080` in the stack.
- A login lasts 90 days. “Abmelden” (log out) ends it immediately, and a new `APP_PASSWORD` logs out all devices.
- After 5 wrong passwords, login from that device is locked for 15 minutes, after 50 in total it is locked for everyone. Devices that are already logged in are not affected. If port 8095 is open in the network, a device can get around the limit of 5, but not the limit of 50. With `127.0.0.1:8095:8080` it cannot do that either.
- Addresses in `PROTECTED` can be neither created nor blocked. If one was already blocked, it is unblocked at the next restart.
- Only use the bookmarklet on pages you trust. If the app unexpectedly asks for your password afterwards, check the address in the browser first.
- If the app runs under a name outside your alias domain, add that name to `APP_HOST` in the stack. Otherwise it reports “Unbekannter Servername” (unknown server name).

To report a vulnerability, see [SECURITY.md](SECURITY.md).

## Enabling blocking

Set `SIEVE_USER` and `SIEVE_PASSWORD` in the stack and restart. The app then maintains exactly one rule named “Alias-Sperrliste” in the filter at your mail provider, ahead of all other rules. Your other rules stay unchanged. Before every change it saves the old filter script to `data/filter-sicherungen`.

- On the first start with an empty database, the app imports addresses that are already in an “Alias-Sperrliste” rule as blocked entries.
- Check it once afterwards: block an alias, send a test mail from outside, and look in the webmailer to see whether your rules are still complete.
- Do not edit the rule by hand in the webmailer. The app overwrites it the next time you block something.
- Discarded mails are gone. If you would rather keep them, set `BLOCK_FOLDER` to an existing folder.
- The delivery address is taken from X-Original-To or Delivered-To. If X-Original-To is missing, To and Cc count as well. In that case a mail that is addressed to you and merely has a blocked alias in Cc is discarded too. When in doubt, use `BLOCK_FOLDER`.

## Bookmarklet

In the app, under “Verbindungen” (connections), drag the button “Alias anlegen” (create alias) to your bookmarks bar. Clicking it on any website opens the app with the service already filled in. If the address of the app changes, drag the button again.

## Bitwarden

Bitwarden can get an alias directly from this app when you create a login. To Bitwarden, the app looks like a self-hosted SimpleLogin.

1. In the app, under “Verbindungen”, open “Einrichten” (set up) next to Bitwarden and press “Schlüssel erzeugen” (generate key).
2. In Bitwarden's generator, choose username, “Forwarded email alias” and the service “SimpleLogin”, then enter the server URL and API key.

The key is only visible right after it is generated, the app stores a checksum. It can only create aliases, at most 20 per hour. “Verbindung trennen” (disconnect) turns the interface off.

Bitwarden requires HTTPS and a name, an IP address does not work. Generating several times within 10 minutes for exactly the same web address returns the same alias.

## iPhone shortcut

Share a website and the alias is in your clipboard. The steps for creating the shortcut are in the app under “Verbindungen”, next to “iPhone-Kurzbefehl”. The shortcut has its own key, independent of Bitwarden. The limit of 20 new aliases per hour applies to both together.

## Temporary aliases

When creating an alias, open “Notiz, Wunschname oder Ablauf” (note, custom name or expiry) and choose 7, 30 or 90 days. After that the app blocks the address, checking every 5 minutes. You can change or remove the expiry in the list. If the server is off at that time, the app catches up after it starts. Without access to your mail provider, you have to add the new rule yourself here too.

## Updating

Replace the files in the `app` folder with the new ones and restart the container. The `data` folder stays, and the app migrates an older database at startup without loss.

## Backup

Everything important is in `data/mailbaffle.db`. Back up the `data` folder regularly. There is also a CSV export in the app.

## Tests

`tests/run.sh` starts a local mail server and tests the server, the Sieve transfer and the user interface. It does not touch mailbox.org or any real server. The script is meant for a Linux system or container, because it needs root, Dovecot 2.3 with ManageSieve, a user named `vmail` and, for the browser tests, Node with Playwright, Google Chrome and Chromium. If Node or the browsers are missing, the Python tests still run and the browser tests are reported as errors.

Real Bitwarden, a real iPhone and the Docker container are not covered.

## Issues and contributions

MailBaffle is a spare-time project. Bug reports and ideas are welcome as issues, in English or German, but there is no promise of support or a reply. Please leave out real passwords, keys and mail addresses.

I do not accept pull requests. If you want to change something, feel free to fork the project.

Please do not report vulnerabilities as an issue, see [SECURITY.md](SECURITY.md).

## Font

Geist, © The Geist Project Authors, SIL Open Font License 1.1, see [app/geist-OFL.txt](app/geist-OFL.txt). The font file is in `app`, the page loads nothing from the internet.

## License

MIT, see [LICENSE](LICENSE).
