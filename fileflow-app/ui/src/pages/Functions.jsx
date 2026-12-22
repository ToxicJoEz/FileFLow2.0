import ContentTransition from '../components/common/ContentTransition';
import PillTabs from '../components/common/PillTabs';
import React from 'react';
import { NavLink, useOutlet, useLocation } from 'react-router-dom';
import { Search, ScanText, FileEdit, Database, FilePen, DraftingCompass } from 'lucide-react';

const functionTabs = [
  { key: 'search', label: 'Search', to: '/functions/search', icon: Search },
  { key: 'pdf-editor', label: 'PDF Editor', to: '/functions/pdf-editor', icon: FilePen },
  { key: 'bulk-edit', label: 'Bulk Edit', to: '/functions/bulk-edit', icon: FileEdit },
  { key: 'pdf-to-cad', label: 'PDF to CAD', to: '/functions/pdf-to-cad', icon: DraftingCompass },
  { key: 'ocr', label: 'OCR', to: '/functions/ocr', icon: ScanText },
  { key: 'metadata', label: 'Metadata', to: '/functions/metadata', icon: Database },
];

export default function Functions() {
  const outlet = useOutlet();
  const location = useLocation();
  const active = functionTabs.find(tab => location.pathname.startsWith(tab.to))?.key;
  return (
    <div className="functions-workspace absolute inset-0 flex flex-col overflow-hidden bg-transparent">
      <nav className="functions-nav" aria-label="Tools">
        <PillTabs id="functions" items={functionTabs} value={active} as={NavLink} label="Tools"/>
      </nav>
      <div className="flex-1 relative z-10 overflow-hidden">
        <ContentTransition viewKey={location.pathname} className="content-transition--tool">{outlet}</ContentTransition>
      </div>
    </div>
  );
}
