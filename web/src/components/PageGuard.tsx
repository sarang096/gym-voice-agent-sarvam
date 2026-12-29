import { Component, type ReactNode } from "react";
import { Button, buttonClass } from "./ui";

/** Shown in place of an empty screen when a page breaks, or when its file can't be loaded any more because the site
 * was updated while it was open. React writes the details to the browser's console. */
export class PageGuard extends Component<{ children: ReactNode }, { broken: boolean }> {
  state = { broken: false };

  static getDerivedStateFromError() {
    return { broken: true };
  }

  render() {
    if (!this.state.broken) return this.props.children;
    return (
      <div role="alert" className="grid min-h-dvh place-content-center px-5 text-center">
        <h1 className="headline text-4xl">This page didn't load</h1>
        <p className="mt-3 text-muted">Reload it to try again. Nothing you saved is lost.</p>
        <div className="mt-8 flex justify-center gap-3">
          <a href="/" className={buttonClass("secondary")}>
            Home
          </a>
          <Button onClick={() => location.reload()}>Reload the page</Button>
        </div>
      </div>
    );
  }
}
