# rpm.321st.dev

[Install Kavita](https://rpm.321st.dev/) · [Download RPMs](https://rpm.321st.dev/packages/) · [Public signing keys](https://rpm.321st.dev/kavita/keys/)

This public site provides stable Kavita RPMs for x86_64 and aarch64 (ARM64),
DNF installation instructions, and signing-key fingerprints.

## Publishing

GitHub Pages deploys from `main` on pushes, hourly, and on manual dispatch.
The custom domain is `rpm.321st.dev`; its Cloudflare CNAME points to
`earth4s.github.io`.

The workflow retrieves `earth4s/KavitaRPM:rpm-builds` into `rpm-metadata/`.
The site stages only the stable repository, its configuration, and public
signing certificates. RPM downloads remain on GitHub Releases.

- `.github/scripts/build.sh` assembles the public artifact using an explicit file list.
- `.github/scripts/public_keys.py` validates and renders public certificates.
- `.github/scripts/packages.py` verifies signatures, all referenced catalog checksums,
  the advertised signer, and DNF signature settings before rendering package details.

Validation failures stop publication. Both supported architectures must have the
same stable version. Update the installation-test link when a newer test run
verifies the stable packages on both architectures.

## Local preview and tests

Use Bash, Git, Python 3 and GnuPG to build the site:

```bash
git clone --depth 1 --branch rpm-builds https://github.com/earth4s/KavitaRPM.git rpm-metadata
bash .github/scripts/build.sh
python3 -m http.server 8000 --bind 127.0.0.1 --directory _site
```

Open http://127.0.0.1:8000/. Remove the generated `_site/` directory before rebuilding.

Run the regression checks with Python 3 and Node.js:

```bash
python3 -m unittest discover -s .github/scripts -p 'test_*.py' -v
node --test .github/scripts/test_main.mjs
```

The dedicated CI job also verifies stable repository setup using the real DNF CLI.

## Public signing keys

The live certificate and fingerprints come from the build repository's `keys/`
directory. `kavita/keys/staged/` holds public certificates pending approval;
`kavita/keys/archive/` holds historical public certificates.

Confirm fingerprints through an independent trusted source. Never commit private
keys or passphrases. See the [signing guide](https://github.com/earth4s/KavitaRPM#configure-signing).
