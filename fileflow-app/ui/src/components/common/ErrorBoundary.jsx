import React from 'react';

// Catches a crash while drawing a screen, so one bug shows a recoverable card
// instead of an empty window. `resetKey` (e.g. the current route) clears the error
// when the user moves to another screen.
export default class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { error: null, info: null, copied: false };
  }

  static getDerivedStateFromError(error) {
    return { error };
  }

  componentDidCatch(error, info) {
    this.setState({ info });
    console.error('Screen crashed:', error, info?.componentStack);
  }

  componentDidUpdate(prevProps) {
    if (this.state.error && prevProps.resetKey !== this.props.resetKey) {
      this.setState({ error: null, info: null, copied: false });
    }
  }

  details() {
    const { error, info } = this.state;
    return [
      `FileFlow error on ${window.location.hash || '#/'}`,
      `${error?.name || 'Error'}: ${error?.message || String(error)}`,
      error?.stack || '',
      info?.componentStack ? `Component stack:${info.componentStack}` : '',
    ].filter(Boolean).join('\n');
  }

  copy = async () => {
    try {
      await navigator.clipboard.writeText(this.details());
      this.setState({ copied: true });
      setTimeout(() => this.setState({ copied: false }), 2000);
    } catch {
      this.setState({ copied: false });
    }
  };

  retry = () => this.setState({ error: null, info: null, copied: false });

  goHome = () => {
    this.retry();
    window.location.hash = '#/';
  };

  render() {
    if (!this.state.error) return this.props.children;
    const fullScreen = this.props.variant === 'app';
    return (
      <div className={`error-boundary ${fullScreen ? 'error-boundary--app' : ''}`} role="alert">
        <div className="error-boundary__card">
          <div className="error-boundary__icon" aria-hidden="true">!</div>
          <h2>Something went wrong on this screen</h2>
          <p>
            The rest of FileFlow is fine and your files were not changed.
            Try again, or go back to Home. If it keeps happening, copy the details and send them to us.
          </p>
          <code className="error-boundary__message">{this.state.error?.message || String(this.state.error)}</code>
          <div className="error-boundary__actions">
            <button type="button" className="error-boundary__primary" onClick={this.retry}>Try again</button>
            <button type="button" onClick={this.goHome}>Go to Home</button>
            <button type="button" onClick={fullScreen ? () => window.location.reload() : this.copy}>
              {fullScreen ? 'Reload app' : this.state.copied ? 'Copied' : 'Copy details'}
            </button>
            {fullScreen && <button type="button" onClick={this.copy}>{this.state.copied ? 'Copied' : 'Copy details'}</button>}
          </div>
        </div>
      </div>
    );
  }
}
