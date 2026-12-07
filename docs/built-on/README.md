# The Office of the CFO docs site

This folder is the documentation site, built with [Docusaurus](https://docusaurus.io/)
and published to <https://databricks-industry-solutions.github.io/office_of_cfo/>.
This README is for people who edit the docs; it is not part of the site.

## Run it locally

You need Node.js 22 (`.nvmrc`; run `nvm use` if you use nvm).

```bash
cd docs/built-on
npm ci            # install the exact versions in package-lock.json
npm start         # live preview at http://localhost:3000/office_of_cfo/
npm run build     # the production build, the same one the workflow runs
npm run serve     # serve that build at http://localhost:3000/office_of_cfo/
```

The landing page is at `/office_of_cfo/` and the docs at `/office_of_cfo/docs/`.
`npm run build` also writes `build/llms.txt` and `build/llms-full.txt`. `npm start`
does not.

## Where things go

| Path | What goes there |
|---|---|
| `content/` | The docs pages. The file path is the page's address under `/docs`: `content/get-started/quick-start.md` is `/docs/get-started/quick-start`. |
| `content/get-started/`, `operate/`, `using-the-app/` | Installing, configuring and using the app. |
| `content/architecture/` | The overview, one page per component in `components/`, and Security. |
| `content/development.md` | Development. Keep this path: `AGENTS.md` and the install skill link to it. |
| `content/built-on/` | The Partner deployment pages. |
| `_category_.json` (in each folder) | The sidebar label, the folder's position, and its generated index page. |
| `src/pages/index.js` | The landing page (with `index.module.css`). |
| `src/css/custom.css` | The Databricks theme: colours, font, flat surfaces, light and dark mode. |
| `static/img/` | Images and the logos. Link images as `/img/<file>`. |
| `diagrams/` | The sources of PNG diagrams. |
| `docusaurus.config.js` | Site settings, navbar, footer and plugins. |

Module READMEs (`data_generation/`, `pipelines/`, `serving/`, `governance/`,
`genie/`, `aibi/`, `samples/`, `app/frontend/perf/`) and `SECURITY.md` stay where
they are. Releases from the team's internal repo update the module READMEs, so the
site summarises them and links to them on GitHub rather than copying them.

### A component page

Each page in `content/architecture/components/` covers one part of the solution, in
about 20 to 40 lines:

1. **What it does**, in a few sentences.
2. **What it creates**: the tables, views, spaces or jobs.
3. **Where it lives**: the folder and entry script, and the `scripts/setup.py` step
   that runs it.
4. **More**: a link to the module's README on GitHub, where there is one.

Check every claim against the code before you add or change one.

## Add or change a page

Every page starts with this frontmatter:

```yaml
---
title: Tenant isolation
description: How one partner deployment keeps each client's data, users and compute apart.
sidebar_position: 2
---
```

- `title` is the page heading, so don't add a `#` heading in the body. Headings are in
  sentence case.
- `description` is one sentence. It appears in `llms.txt`, in search results and on
  the folder's index page.
- `sidebar_position` orders pages within their folder.

Write for the page's reader: Get started and Configure and operate for the person
installing, Using the app for finance users, Architecture and Development for
contributors, Partner deployment for a partner's architect. Keep sentences short and
address the reader as "you", as the repo's README does.

## Rules

**Keep it public and partner-neutral.** This site is public. Don't name customers,
partners or prospects, and don't name a real company as the model for an industry
(see `AGENTS.md`). Don't include internal links (`go/...`), workspace URLs, ids or
internal hostnames.

**Structure**
- Don't rename a published page, because its address would change. If the title
  changes, keep the file name, or keep the old address with a `slug`.
- Keep each fact in one place. The repo's README holds the pitch, the quick start and
  the link to this site; `AGENTS.md` holds the rules for coding agents. Link to them
  rather than copying them.

**Links, diagrams and images**
- Link to another page by its file path (`./tenant-isolation.md`), so the build checks
  the link. Link to files elsewhere in the repo by their GitHub URL on `main`.
- Write new diagrams as Mermaid code blocks in the page, so they stay text. For a PNG
  diagram, keep its source in `diagrams/` and regenerate the PNG from it.
- Give every image alt text. Take screenshots from a fresh install for the fictional
  company "Acme Corp", and retake them when the screens change.

**After each release**
- Code reaches this repo through release pull requests from the team's internal repo,
  and releases leave `docs/` and the README alone. So code and docs don't change in
  the same pull request.
- After a release merges, check its changes to `scripts/setup.py`, `databricks.yml`,
  `resources/` and the module READMEs, and update the Get started, Configure and
  operate, component and Partner deployment pages in a follow-up pull request.
- Before each Built-On review round, tag the commit you submit (for example
  `builton-review-1`), so the reviewed version can always be found.

## Before you open a pull request

1. `npm run build` passes. Broken links, anchors, Markdown links and images fail it.
2. Look at the changed pages with `npm run serve`, in light and dark mode.
3. Nothing internal slipped in:

   ```bash
   rg -n -i 'go/[a-z]+([^a-z-]|$)|\.cloud\.databricks\.com|azuredatabricks\.net|databricksapps\.com|dev\.databricks\.com' content src
   ```

## Dependencies

The Docusaurus packages are pinned to exact versions. Update all `@docusaurus/*`
packages together, run `npm install`, and commit the new `package-lock.json`.

If your npm uses a private registry or mirror, point the lockfile back at the public
registry before you commit, so `npm ci` works in GitHub Actions:

```bash
sed -i.bak 's#https://<your-registry-host>/#https://registry.npmjs.org/#g' package-lock.json && rm package-lock.json.bak
```

## Publishing

A merge to `main` that touches `docs/built-on/` runs `.github/workflows/docs.yml`,
which builds the site and deploys it to GitHub Pages. You can also run the workflow
by hand from the Actions tab.
