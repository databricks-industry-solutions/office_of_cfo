// @ts-check

const repo = 'https://github.com/databricks-industry-solutions/office_of_cfo';

/** @type {import('@docusaurus/types').Config} */
const config = {
  title: 'Office of the CFO',
  tagline: 'A month-end close and FP&A app for finance teams, built on Databricks.',
  url: 'https://databricks-industry-solutions.github.io',
  baseUrl: '/office_of_cfo/',
  organizationName: 'databricks-industry-solutions',
  projectName: 'office_of_cfo',
  trailingSlash: false,
  onBrokenLinks: 'throw',
  onBrokenAnchors: 'throw',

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
          routeBasePath: '/',
          showLastUpdateTime: true,
        },
        blog: false,
        pages: false,
      }),
    ],
  ],

  plugins: [
    [
      'docusaurus-plugin-llms',
      {
        docsDir: [{ path: 'content', routeBasePath: '/' }],
        title: 'Office of the CFO',
        description:
          'A month-end close and FP&A app for finance teams, built on Databricks: install, how it works, architecture, development and partner deployment.',
        includeOrder: [
          'index.md',
          'install.md',
          'how-it-works.md',
          'architecture.md',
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
      navbar: {
        title: 'Office of the CFO',
        items: [{ href: repo, label: 'GitHub', position: 'right' }],
      },
      footer: {
        style: 'dark',
        copyright: '© 2025 Databricks, Inc.',
      },
    }),
};

module.exports = config;
