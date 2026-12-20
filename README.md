# rpm.321st.dev

[Installation guide](https://rpm.321st.dev/) · [Kavita packages](https://rpm.321st.dev/packages/) · [Public signing keys](https://rpm.321st.dev/kavita/keys/)

The site provides DNF setup commands for stable and nightly Kavita builds,
direct downloads for x86_64 and ARM64, and the active signing fingerprints.
The published configuration enables stable by default. Nightly is opt-in: its
installation commands enable nightly and disable stable persistently in the local
repository files, and select the published nightly version explicitly. Ordinary
DNF upgrades then stay on nightly. Re-enabling stable later is a deliberate channel
change that requires a compatible database or backup restore.

## Publishing

GitHub Pages uses GitHub Actions to deploy on pushes to `main`, hourly and on
manual dispatch. The custom domain is `rpm.321st.dev` with HTTPS enabled.
In Cloudflare DNS, the `rpm` CNAME points to `earth4s.github.io`.

The workflow checks out the public [rpm-builds branch](https://github.com/earth4s/KavitaRPM/tree/rpm-builds)
in `rpm-metadata/`. The RPM binaries stay on [GitHub Releases](https://github.com/earth4s/KavitaRPM/releases).

- `.github/scripts/build.sh` assembles the website and public repository files under `_site/`.
- `.github/scripts/public_keys.py` checks the public certificates and renders the key directory.
- `.github/scripts/packages.py` checks each signed metadata index, the primary catalog checksum and the DNF configuration. It reads versions, build dates, file sizes and download links from the catalogs. Both architectures must have the same version within each channel.

The workflow stops before upload if validation fails. The installation test link on the homepage records a specific test run. Update it only when a newer run verifies both channels on both architectures.

All catalogs referenced by the signed metadata index must exist and match their checksums.
Each channel directory must have its matching repository configuration. The release tag's
signing fingerprint must match the advertised `SIGNING-FINGERPRINT`; update both channels
to the advertised signer during a rotation before publishing the site.

The downloaded nightly configuration remains disabled by default. The installation
page's commands save the selected channel before running DNF, downloading only that
channel's published file. They generate a disabled configuration for the other channel
locally, so stable-only and nightly-only publication both work. The commands replace
the local `kavita-stable.repo` and `kavita-nightly.repo` files, enable only the selected
channel persistently, and exclude the other channel during the install transaction.
Selecting stable therefore disables an old nightly repository too. Do not reuse a
newer nightly database with an older stable build; restore a compatible backup or
use a fresh configuration. Nightly upgrade commands stop the service,
create a private configuration/database backup, update Kavita and restart it only
after success. Both commands also use a quoted stable-repository glob, which is
safe when the exact stable repository ID is absent.

Run the regression checks with Python 3, GnuPG, Bash and Node.js:

```bash
python3 -m unittest discover -s .github/scripts -p 'test_*.py' -v
node --test .github/scripts/test_main.mjs
```

## Local preview

From a clean checkout with Bash, Git, Python 3 and GnuPG installed, run the same build as Pages.

```bash
git clone --depth 1 --branch rpm-builds https://github.com/earth4s/KavitaRPM.git rpm-metadata
bash .github/scripts/build.sh
python3 -m http.server 8000 --bind 127.0.0.1 --directory _site
```

Open [the local preview](http://127.0.0.1:8000/). Before rebuilding, move or remove the generated `_site/` directory. Refresh the public metadata with `git -C rpm-metadata pull --ff-only`.

## Kavita public keys

[Public key directory](https://rpm.321st.dev/kavita/keys/)

- `kavita/keys/` contains the public key page. Pages adds the live certificate `RPM-GPG-KEY-321st`, `FINGERPRINT` and `SIGNING-FINGERPRINT` from KavitaRPM's `rpm-builds` branch.
- `kavita/keys/staged/` accepts optional ASCII-armored public certificates before a rotation. Use the uppercase primary fingerprint as the filename, e.g. `<PRIMARY>.asc`. Verify the fingerprint independently and remove the staged copy after rollover. DNF uses only the live URL.
- `kavita/keys/archive/` receives historical public certificates from the same build branch. Each filename includes the primary fingerprint and SHA-256 digest of the certificate so successive subkeys under one primary retain separate snapshots.

Never commit a private key, passphrase or revocation certificate here. Pages validates the public certificates and fingerprint files before deployment. See the [maintainer instructions](https://github.com/earth4s/KavitaRPM#configure-signing) for the protected signing environment.
