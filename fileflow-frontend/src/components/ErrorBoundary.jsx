import React from 'react';
import { AlertTriangle, RotateCw } from 'lucide-react';

/*
 * Catches a crash inside one page so the top bar, sidebar and footer stay usable.
 * Keyed by route in the layouts, so moving to another page clears the error.
 */
export default class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { error: null };
  }

  static getDerivedStateFromError(error) {
    return { error };
  }

  componentDidCatch(error, info) {
    // Keep the details in the console for debugging; nothing is sent anywhere.
    console.error('Page crashed:', error, info?.componentStack);
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="page-error" role="alert">
        <div className="page-error__icon" aria-hidden="true"><AlertTriangle size={22} /></div>
        <h1 className="page-error__title">This page ran into a problem.</h1>
        <p className="page-error__text">
          The rest of the site still works. Reloading usually fixes it; if it keeps happening, tell us on the Contact page.
        </p>
        <button type="button" className="btn-primary" onClick={() => window.location.reload()}>
          <RotateCw size={16} aria-hidden="true" /> Reload the page
        </button>
      </div>
    );
  }
}
