import React from 'react';

// Shared backdrop for the startup splash and the login screen: slow-drifting colour
// glows over a faint grid. Glows are plain radial gradients moved with transforms
// (no blur filters), so it stays smooth on older integrated graphics.
export default function AuroraBackdrop() {
  return (
    <div className="aurora" aria-hidden="true">
      <span className="aurora__orb aurora__orb--violet" />
      <span className="aurora__orb aurora__orb--plum" />
      <span className="aurora__orb aurora__orb--gold" />
      <span className="aurora__mesh" />
    </div>
  );
}
