import Link from '@docusaurus/Link';
import useBaseUrl from '@docusaurus/useBaseUrl';
import Layout from '@theme/Layout';
import styles from './index.module.css';

const REPO = 'https://github.com/databricks-industry-solutions/office_of_cfo';

const INSIDE = [
  {
    title: 'Month-End Close',
    text: 'Tasks, four-eyes approvals, the trial balance and reconciliation breaks. Accountants post adjustments in the app instead of in Excel, and controllers approve them.',
    to: '/docs/using-the-app/month-end-close',
  },
  {
    title: 'FP&A',
    text: 'Variance against budget and prior year, 24 months of governed history, scenario planning and benchmarking against listed peers.',
    to: '/docs/using-the-app/fpa',
  },
  {
    title: 'Genie',
    text: 'The CFO asks questions in plain language and gets answers from the same governed numbers.',
    to: '/docs/architecture/components/genie',
  },
  {
    title: 'Governed in Unity Catalog',
    text: 'Data-quality checks catch reconciliation breaks and propose repairs, and every number traces back to its source.',
    to: '/docs/architecture/overview',
  },
];

const PATHS = [
  { title: 'Evaluate it', text: "What the app does, what's in it, and the Databricks terms used here.", to: '/docs' },
  { title: 'Install it', text: 'What you need, then one command to install it into your own workspace.', to: '/docs/get-started/quick-start' },
  { title: 'Extend it', text: 'The repo layout, running the app locally, the tests and the rules for changes.', to: '/docs/development' },
  { title: 'Host it for clients', text: 'Deployment models, tenant isolation and onboarding for partners.', to: '/docs/partner-deployment' },
];

function CardGrid({ items }) {
  return (
    <div className={styles.grid}>
      {items.map((item) => (
        <Link key={item.title} to={item.to} className={styles.card}>
          <h3>{item.title}</h3>
          <p>{item.text}</p>
        </Link>
      ))}
    </div>
  );
}

export default function Home() {
  const screenshot = useBaseUrl('/img/screenshots/close-dashboard.png');
  return (
    <Layout
      title="Finance on Databricks"
      description="An app for finance teams, built on Databricks, that puts the CFO's numbers on one governed platform."
    >
      <header className={styles.hero}>
        <div className="container">
          <p className={styles.eyebrow}>Databricks industry solution</p>
          <h1 className={styles.title}>Office of the CFO</h1>
          <p className={styles.lead}>
            An app for finance teams, built on Databricks. It puts the CFO&apos;s numbers on one governed platform,
            where every figure traces back to its source. It runs as one Databricks App, comes with sample data for
            five industries, and installs into your own workspace with one command.
          </p>
          <div className={styles.buttons}>
            <Link className="button button--primary button--lg" to="/docs/get-started/quick-start">
              Get started
            </Link>
            <Link className="button button--secondary button--outline button--lg" href={REPO}>
              View on GitHub
            </Link>
          </div>
        </div>
      </header>

      <main className="container">
        <figure className={styles.shot}>
          <img
            src={screenshot}
            alt="Close Dashboard: go/no-go, close progress, data-quality checks and task breakdown"
          />
          <figcaption>The Close Dashboard, from a fresh install for the fictional company Acme Corp.</figcaption>
        </figure>

        <section className={styles.section}>
          <h2>What's inside</h2>
          <CardGrid items={INSIDE} />
        </section>

        <section className={styles.section}>
          <h2>Find your way</h2>
          <CardGrid items={PATHS} />
        </section>
      </main>
    </Layout>
  );
}
