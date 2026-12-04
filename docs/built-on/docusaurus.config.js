// @ts-check

const repo = 'https://github.com/databricks-industry-solutions/office_of_cfo';

/** @type {import('@docusaurus/types').Config} */
const config = {
  title: 'Office of the CFO',
  tagline: 'A month-end close and FP&A app for finance teams, built on Databricks.',
  favicon: 'img/databricks-icon.svg',
  url: 'https://databricks-industry-solutions.github.io',
  baseUrl: '/office_of_cfo/',
  organizationName: 'databricks-industry-solutions',
  projectName: 'office_of_cfo',
  trailingSlash: false,
  onBrokenLinks: 'throw',
  onBrokenAnchors: 'throw',

  stylesheets: [
    'https://fonts.googleapis.com/css2?family=DM+Sans:ital,opsz,wght@0,9..40,400..700;1,9..40,400..700&display=swap',
  ],

  markdown: {
    format: 'detect',
    mermaid: true,
    hooks: {
      onBrokenMarkdownLinks: 'throw',
      onBrokenMarkdownImages: 'throw',
    },
  },
  themes: ['@docusaurus/theme-mermaid'],

  presets: [
    [
      'classic',
      /** @type {import('@docusaurus/preset-classic').Options} */
      ({
        docs: {
          path: 'content',
          routeBasePath: 'docs',
          showLastUpdateTime: true,
        },
        blog: false,
        theme: {
          customCss: './src/css/custom.css',
        },
      }),
    ],
  ],

  plugins: [
    [
      'docusaurus-plugin-llms',
      {
        docsDir: [{ path: 'content', routeBasePath: 'docs' }],
        title: 'Office of the CFO',
        description:
          'A month-end close and FP&A app for finance teams, built on Databricks: install, operation, how it works, architecture, development and partner deployment.',
        includeOrder: [
          'index.md',
          'get-started/quick-start.md',
          'get-started/genie-code.md',
          'get-started/what-gets-created.md',
          'operate/configuration.md',
          'operate/troubleshooting.md',
          'using-the-app/industries.md',
          'using-the-app/month-end-close.md',
          'using-the-app/fpa.md',
          'using-the-app/periods-personas-sources.md',
          'architecture/overview.md',
          'architecture/components/the-app.md',
          'architecture/components/bundle-and-setup.md',
          'architecture/components/synthetic-data.md',
          'architecture/components/pipeline.md',
          'architecture/components/serving-views.md',
          'architecture/components/governance.md',
          'architecture/components/genie.md',
          'architecture/components/ai-roi-dashboards.md',
          'architecture/components/close-support.md',
          'architecture/components/adhoc-samples.md',
          'architecture/security.md',
          'development.md',
          'built-on/deployment-models.md',
          'built-on/tenant-isolation.md',
          'built-on/tenant-onboarding.md',
        ],
      },
    ],
  ],

  themeConfig:
    /** @type {import('@docusaurus/preset-classic').ThemeConfig} */
    ({
      colorMode: {
        respectPrefersColorScheme: true,
      },
      navbar: {
        title: 'Office of the CFO',
        logo: {
          alt: 'Databricks',
          src: 'img/databricks-logo.svg',
          srcDark: 'img/databricks-logo-dark.svg',
        },
        items: [
          { type: 'doc', docId: 'index', label: 'Docs', position: 'left' },
          { to: '/docs/partner-deployment', label: 'Partner deployment', position: 'left' },
          { href: repo, label: 'GitHub', position: 'right' },
        ],
      },
      footer: {
        style: 'dark',
        links: [
          {
            title: 'Docs',
            items: [
              { label: 'Introduction', to: '/docs' },
              { label: 'Install', to: '/docs/get-started/quick-start' },
              { label: 'Architecture', to: '/docs/architecture/overview' },
              { label: 'Security', to: '/docs/architecture/security' },
            ],
          },
          {
            title: 'Repository',
            items: [
              { label: 'GitHub', href: repo },
              { label: 'License', href: `${repo}/blob/main/LICENSE.md` },
              { label: 'Security policy', href: `${repo}/blob/main/SECURITY.md` },
            ],
          },
        ],
        copyright: '© 2025 Databricks, Inc.',
      },
    }),
};

module.exports = config;
