# Deploying Boroughitis

The site is fully static (no backend). A tiny stdlib-only script assembles
the files to publish into `dist/`, and deploy is "copy `dist/` to a web host." Cloudflare Pages is the cleanest free
option: unlimited bandwidth, fast global CDN, free custom domains, auto-
deploys on git push.

## One-time setup (~10 minutes)

### 1. Create a GitHub repo

If you don't have GitHub set up:
- Sign up at <https://github.com> (free)
- Install the GitHub Desktop app, or use the CLI:

```bash
# from the project folder
git init
git add .
git commit -m "initial boroughitis"
```

Then create an empty repo on github.com (call it `boroughitis`) and push:

```bash
git remote add origin https://github.com/YOUR_USERNAME/boroughitis.git
git branch -M main
git push -u origin main
```

### 2. Connect Cloudflare Pages

- Go to <https://dash.cloudflare.com/> (sign up if needed — free)
- Sidebar → **Workers & Pages** → **Create application** → **Pages** → **Connect to Git**
- Authorize GitHub, pick the `boroughitis` repo
- On the build config screen:
  - **Framework preset:** None
  - **Build command:** `python3 scripts/build_site.py`
  - **Build output directory:** `dist`
  - **Root directory:** *(leave blank)*
- Click **Save and Deploy**

Within ~30 seconds you get a URL like `boroughitis-abc.pages.dev`. That's it.

### 3. Custom domain (optional)

In the Pages project → **Custom domains** → **Set up a custom domain** →
type yours (e.g. `boroughitis.com`) → follow DNS instructions. If you bought
the domain through Cloudflare, it's two clicks. Other registrars need a
single CNAME record.

## Updating the site

Every time you push to `main`, Cloudflare rebuilds and deploys automatically:

```bash
git add .
git commit -m "add new munis to schedule"
git push
```

Live in ~30 seconds.

## What gets shipped

`scripts/build_site.py` wipes and recreates `dist/` and copies only an
explicit allowlist into it:

- `index.html`, `styles.css`, `game.js`, `_headers` (required; the build
  exits non-zero if any is missing)
- `favicon.svg` (only if present)
- `data/*.json`
- `data/outlines/*.svg`

Everything else (`scripts/`, `tests/`, `.github/`, `*.md`, ...) stays out of
the deployed site. The script prints the file count and total bytes (about
6.9 MB, most of it the 564 SVG outlines). Run it locally with
`python3 scripts/build_site.py` (or `--out some/dir`); `dist/` is gitignored.
If you add a new file the site needs, add it to the allowlist in the script.

**Updating the Pages dashboard:** the build command and output directory
must be changed by hand in the Cloudflare dashboard (Pages project →
Settings → Builds). Until then the old config (blank build command, output
directory `/`) keeps working, but it still publishes the whole repo.

## Caching and security headers

`_headers` (repo root) is read by Cloudflare Pages and sets cache rules and
security headers: `index.html` is always revalidated, `game.js`/`styles.css`
cache for an hour (they are not content-hashed), `data/*.json` for five
minutes, and outlines for a week. The CSP allows only same-origin resources;
`style-src-attr 'unsafe-inline'` is needed because `game.js` writes an inline
`style` attribute for the stats bars. If you add inline scripts, external
hosts or fonts, update the CSP in `_headers` too.

## Other hosts

If you ever want to switch:

- **Netlify Drop** (<https://app.netlify.com/drop>) — drag the project
  folder, get a URL in 30 seconds. No git needed.
- **Vercel** — run `npx vercel` from the project root.
- **GitHub Pages** — free, slightly more configuration, ties URL to your
  GitHub username.

All three are interchangeable for a static site like this.
