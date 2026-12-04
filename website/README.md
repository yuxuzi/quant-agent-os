# Website

The product site at <https://quantagentos.com>: a static Vite and React page. It is not part of the
platform package and is not installed with it.

## Work on it locally

```bash
npm ci --prefix website
npm run dev --prefix website        # http://127.0.0.1:5173
```

`website/start_local.sh` also starts the demo bridge (`demo_bridge.py`), so the demo section calls the
tools live. The published site has no bridge: its demo shows the recorded responses and labels them.

`npm run build` also prerenders the page into `dist/index.html` (`src/entry-server.tsx`, `prerender.mjs`), so
crawlers and link previews read the content without running scripts.

## Keep the demo true

The published demo shows excerpts of real responses from the Portfolio Intelligence server, in
`src/data/recordedResponses.ts`. After a tool, the demo data, or a scenario changes, record them again:

```bash
uv run python website/demo_bridge.py      # in one terminal
uv run python website/record_demo.py      # in another
```

The link-preview image `public/og-image.png` is drawn from `social/og-image.html`; the command to redraw it
is at the top of that file.

## Publish

[`.github/workflows/website.yml`](../.github/workflows/website.yml) builds the site and deploys it to
GitHub Pages on each push to `main` that changes `website/`, and on demand (Actions, Website, Run
workflow). The domain is in [`public/CNAME`](public/CNAME); the workflow fails if the build lacks it.

### One-time setup

1. **Verify the domain for the account** (stops anyone else's repository from claiming it). GitHub,
   profile picture, Settings, Pages, Add a domain: `quantagentos.com`. GitHub shows a TXT record; add
   it at the registrar, then click Verify.
2. **DNS at the registrar.** Remove any parking or forwarding records for the apex and `www`, then add:

   | Type | Host | Value |
   | --- | --- | --- |
   | A | `@` | `185.199.108.153` |
   | A | `@` | `185.199.109.153` |
   | A | `@` | `185.199.110.153` |
   | A | `@` | `185.199.111.153` |
   | AAAA | `@` | `2606:50c0:8000::153` |
   | AAAA | `@` | `2606:50c0:8001::153` |
   | AAAA | `@` | `2606:50c0:8002::153` |
   | AAAA | `@` | `2606:50c0:8003::153` |
   | CNAME | `www` | `yuxuzi.github.io` |

   Check with `dig +short quantagentos.com` and `dig +short www.quantagentos.com`.
3. **Pages source.** Repository, Settings, Pages, Build and deployment, Source: **GitHub Actions**.
4. **First deploy.** Merge the change that added the workflow, or run it from the Actions tab.
5. **Custom domain and HTTPS.** Settings, Pages, Custom domain: `quantagentos.com`, Save. When the DNS
   check passes and the certificate is issued (minutes to an hour), tick **Enforce HTTPS**.
   `www.quantagentos.com` then redirects to the apex.

### Check it

```bash
curl -sI https://quantagentos.com | head -1          # HTTP/2 200
curl -sI http://quantagentos.com | grep -i location  # https://quantagentos.com/
curl -sI https://www.quantagentos.com | grep -i location
```
