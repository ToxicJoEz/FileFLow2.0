import React from 'react';
import { useSharedSearchEngine } from '../context/SearchEngineContext';
import SearchLayoutClassic from '../components/search-layouts/SearchLayoutClassic';

export default function Search() {
  // The engine lives in AppLayout so searches survive leaving this page.
  const engine = useSharedSearchEngine();
  return <SearchLayoutClassic engine={engine} />;
}
