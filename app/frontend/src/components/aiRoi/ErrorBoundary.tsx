import { Component, type ErrorInfo, type ReactNode } from "react";
import { Button } from "../ui";

/** Keeps a failure inside the AI ROI module (a render error, or its lazy chunk not loading). */
export class AiRoiErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state: { error: Error | null } = { error: null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("AI ROI module failed", error, info.componentStack);
  }

  render() {
    if (!this.state.error) return this.props.children;
    // a lazy chunk that failed to load (e.g. after a redeploy) stays failed until the page reloads
    const chunk = isChunkError(this.state.error);
    return (
      <div role="alert" data-testid="ai-roi-module-error" className="tile ring-1 ring-line p-10 text-center">
        <p className="text-sm font-medium text-fg">The AI ROI module could not be shown.</p>
        <p className="mt-1 text-xs text-fg-muted">The rest of the app is unaffected.</p>
        <Button variant="outline" size="sm" className="mt-4"
                onClick={() => (chunk ? window.location.reload() : this.setState({ error: null }))}>
          {chunk ? "Reload the page" : "Try again"}
        </Button>
      </div>
    );
  }
}

/** A dynamic import that failed: the module's code could not be fetched. */
export function isChunkError(e: Error): boolean {
  return e.name === "ChunkLoadError"
    || /dynamically imported module|Importing a module script failed|error loading dynamically imported/i.test(e.message);
}
