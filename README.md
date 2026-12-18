# rpm.321st.dev

Static website for the 321st RPM repository.

Website: https://rpm.321st.dev/

## Structure

- `index.html`: homepage.
- `packages/index.html`: package listing; add explicit links as packages are published.
- `assets/css/main.css`: shared stylesheet.
- `assets/js/main.js`: optional browser JavaScript.
- `assets/images/` and `assets/fonts/`: local assets.
- `404.html`: custom error page.
- `favicon.svg`: site icon.
- `robots.txt` and `sitemap.xml`: crawler configuration.
- `CNAME`: custom domain.
- `.nojekyll`: serve plain static files without Jekyll.

## Hosting

GitHub Pages deploys through GitHub Actions from `main`, with custom domain
`rpm.321st.dev` and HTTPS enabled.

Cloudflare DNS for `321st.dev`: CNAME `rpm` pointing to `earth4s.github.io`.
Do not add the repository name to the DNS target.

The GitHub Actions Pages workflow deploys the static site directly. It retrieves the public `rpm-builds` branch of `earth4s/KavitaRPM` and stages signed DNF metadata under `/kavita/`. It runs on pushes to `main`, hourly, and on manual dispatch. Configure Pages to use GitHub Actions as its publishing source.

## Local preview

From the repository root, use a static HTTP server, for example:

```bash
python3 -m http.server 8000
```

Open http://localhost:8000/ in a browser.

## Publishing packages

Kavita's signed RPM packages are published as versioned GitHub Release assets in [earth4s/KavitaRPM](https://github.com/earth4s/KavitaRPM/releases). DNF metadata comes from the separate `rpm-builds` branch. A package is listed only after this branch contains its signed metadata and repository configuration. Private keys are never deployed.

Until the first signed RPM release is published, the Packages page reports that no packages are available. See the [KavitaRPM installation and maintainer guide](https://github.com/earth4s/KavitaRPM).

## Kavita public keys

[Public key directory](https://rpm.321st.dev/kavita/keys/)

- `kavita/keys/` contains the public key page. Pages adds the live certificate `RPM-GPG-KEY-321st`, `FINGERPRINT` and `SIGNING-FINGERPRINT` from KavitaRPM's `rpm-builds` branch.
- `kavita/keys/staged/` accepts optional ASCII-armored public certificates before a rotation. Use the uppercase primary fingerprint as the filename, e.g. `<PRIMARY>.asc`. Verify the fingerprint independently and remove the staged copy after rollover. DNF uses only the live URL.
- `kavita/keys/archive/` receives historical public certificates from the same build branch. Each filename includes the primary fingerprint and SHA-256 digest of the certificate so successive subkeys under one primary retain separate snapshots.

Never commit a private key, passphrase or revocation certificate here. Pages validates the public certificates and fingerprint files before deployment. See the [maintainer instructions](https://github.com/earth4s/KavitaRPM#configure-signing) for the protected signing environment.
